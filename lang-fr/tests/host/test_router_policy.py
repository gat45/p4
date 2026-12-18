import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import router
class Tests(unittest.TestCase):
    def test_explicit_anchor_required(self):
        r=router.Router(None,heads=("char",))
        # Force each wrong classifier output to isolate the policy.
        for wrong in range(5):
            r.route=lambda _:wrong
            for phrase in ("bonne nuit","ouvre la porte","joue de la musique",
                           "aucune action","ne cherche pas les abeilles",
                           "batterie et météo"):
                self.assertEqual(r.tool_candidate(phrase),5)
        for i,phrase in enumerate(("batterie","météo","quelle heure","calcule 3 plus 8","cherche le jasmin")):
            r.route=lambda _,i=i:i
            self.assertEqual(r.tool_candidate(phrase),i)
            r.route=lambda _,i=i:(i+1)%5
            self.assertEqual(r.tool_candidate(phrase),5)
if __name__=="__main__":unittest.main(verbosity=2)
