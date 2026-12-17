import json
import threading
import unittest
from unittest.mock import patch

from parallel import Snapshot, execute, validate, _dispatch, run_turn

def call(cid, name, args=None):
    return {'id':cid,'type':'function','function':{'name':name,'arguments':json.dumps(args or {})}}

def batch(*calls):
    return json.dumps({'tool_calls':list(calls)})

class ParallelTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = Snapshot(2048,512,39,100,True)

    def test_snapshot_and_order(self):
        out = execute(batch(call('a','memory_fit',{'bytes':1536}),call('b','neuron_status')),self.snapshot)
        self.assertEqual([x['tool_call_id'] for x in out],['a','b'])
        self.assertTrue(json.loads(out[0]['content'])['fits'])
        self.assertEqual(json.loads(out[1]['content']),{'active':39,'total':100})

    def test_actual_concurrency(self):
        gate = threading.Barrier(2,timeout=3)
        threads = set()
        def checked(*args):
            threads.add(threading.get_ident())
            gate.wait()
            return _dispatch(*args)
        with patch('parallel._dispatch',side_effect=checked):
            self.assertEqual(len(execute(batch(call('a','resource_status'),call('b','neuron_status')),self.snapshot)),2)
        self.assertEqual(len(threads),2)

    def test_invalid_batch_never_executes(self):
        with patch('parallel._dispatch') as dispatch:
            with self.assertRaises(ValueError):
                execute(batch(call('a','resource_status'),call('b','unknown')),self.snapshot)
            dispatch.assert_not_called()

    def test_duplicate_id(self):
        with self.assertRaises(ValueError):
            validate(batch(call('a','resource_status'),call('a','neuron_status')))

    def test_budgets_and_types(self):
        for bad in (True,-1,2147483648,1.0,'1'):
            with self.assertRaises(ValueError):
                validate(batch(call('a','memory_fit',{'bytes':bad})))
        for calls in ([],[call(str(i),'neuron_status') for i in range(5)]):
            with self.assertRaises(ValueError):
                validate(batch(*calls))

    def test_duplicate_json_and_nonfinite(self):
        with self.assertRaises(ValueError):
            validate('{"tool_calls":[],"tool_calls":[]}')
        for args in ('{"bytes":1,"bytes":2}','{"bytes":NaN}'):
            c=call('a','memory_fit')
            c['function']['arguments']=args
            with self.assertRaises(ValueError):
                validate(batch(c))

    def test_resource_reserve_and_input_immutability(self):
        s=Snapshot(256,512,0,100,False)
        result=execute(batch(call('a','memory_fit',{'bytes':1})),s)
        self.assertFalse(json.loads(result[0]['content'])['fits'])
        self.assertEqual(s.free_ram,256)

    def test_two_model_turns_and_no_recursive_call(self):
        requests = []
        def model(**kw):
            requests.append(kw)
            if len(requests) == 1:
                return {'role':'assistant','content':None,'tool_calls':[
                    call('a','resource_status'),call('b','neuron_status')]}
            return {'role':'assistant','content':'Terminé'}
        messages=[{'role':'user','content':'État ?'}]
        self.assertEqual(run_turn(model,messages,self.snapshot)['content'],'Terminé')
        self.assertTrue(requests[0]['parallel_tool_calls'])
        self.assertFalse(requests[1]['parallel_tool_calls'])
        self.assertEqual([msg['tool_call_id'] for msg in requests[1]['messages'][-2:]],['a','b'])
        self.assertEqual(len(messages),1)

        def endless(**kw):
            return {'role':'assistant','content':None,
                    'tool_calls':[call('a','resource_status')]}
        with self.assertRaisesRegex(ValueError,'must finish'):
            run_turn(endless,messages,self.snapshot)

    def test_invalid_snapshot(self):
        with self.assertRaises(ValueError):
            Snapshot(1,2,101,100,False)

if __name__ == '__main__':
    unittest.main()
