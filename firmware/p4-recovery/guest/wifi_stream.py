"""Optional host-only build experiment on top of the Meck R2.12 overlay."""
def optimize(s):
    def edit(old,new):
        nonlocal s
        if s.count(old)!=1:
            raise ValueError(old)
        s=s.replace(old,new)
    # A single +IPD can contain many frames. Process a full buffer before
    # consuming the next byte. An incomplete frame occupies at most 174 bytes.
    edit('if (_stream_len < (int)sizeof(_stream_buf)) {',
         '''static_assert(sizeof(_stream_buf) >= MAX_FRAME_SIZE + 3);
            if (_stream_len == (int)sizeof(_stream_buf)) parseStreamFrames();
            if (_stream_len < (int)sizeof(_stream_buf)) {''')
    edit('            _ipd_remain = data_len;', '''            if (data_len <= 0) {
                _line_len = 0;
                continue;
            }
            _ipd_remain = data_len;''')
    # Preserve the tail of a large SDIO read. drainLines preserves parser state.
    a=s.index('    int space = RX_BUF_SIZE - _rx_len;')
    b=s.index('    return true;',a)
    s=s[:a]+'''    size_t off = 0;
    while (off < buf.size()) {
        if (_rx_len == RX_BUF_SIZE) drainLines();
        size_t count = RX_BUF_SIZE - _rx_len;
        if (count > buf.size() - off) count = buf.size() - off;
        memcpy(_rx_buf + _rx_len, buf.data() + off, count);
        _rx_len += count;
        off += count;
    }
'''+s[b:]
    edit('if (!_at) return false;\n\n    uint32_t flag = _at->get_irq_flag();',
         '''if (!_at) return false;

    uint32_t flag = _at->get_irq_flag();
    if (flag == UINT32_MAX) return false;''')
    edit('C6WIFI_LOG("no SSID configured");','C6WIFI_LOG("join skipped: network name empty");')
    edit('if (!atCmd("AT+CWMODE=1", 2000)) return false;',
         '''if (!atCmd("AT+CWMODE=1", 2000)) {
        C6WIFI_LOG("station mode failed");
        return false;
    }''')
    edit('C6WIFI_LOG("CWJAP failed");','C6WIFI_LOG("network join failed");')
    edit('C6WIFI_LOG("recv frame: %d bytes", frame_len);','// Avoid synchronous UART output per frame.')
    edit('C6WIFI_LOG("+IPD: client=%d len=%d", _client_id, data_len);','// Avoid synchronous UART output per packet.')
    return s
