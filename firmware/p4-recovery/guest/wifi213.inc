// Called once per meck_task iteration. No task, timer or second SDIO owner.
void SerialC6WiFiInterface::step(Stage next, uint32_t pause) {
    phase = next;
    since = millis();
    delayMs = pause;
    waiting = false;
    _got_ok=false; _got_error=false; _got_prompt=false; confirmed=false;
}

void SerialC6WiFiInterface::dropClient() {
    _client_connected = false;
    _client_id = -1;
    _stream_len = _send_queue_len = _recv_queue_len = 0;
    rxHead = txHead = 0;
}

void SerialC6WiFiInterface::forceDown() {
    dropClient();
    clearBuffers();
    _rx_len = 0;
    _enabled = _wifi_connected = _link_wedged = false;
    _ip_addr[0] = 0;
    wanted = stopping = false;
    step(Off);
}

void SerialC6WiFiInterface::enable() {
    if (!_begun || !_at || wanted) return;
    if (!_ssid[0]) { C6WIFI_LOG("join skipped: network name empty"); return; }
    wanted = true;
    retries = 0;
    if (phase == Off) step(Station);
}

void SerialC6WiFiInterface::disable() {
    wanted = false;
    // Finish any outstanding operation first. Never send an AT command
    // while the module is expecting a binary payload.
    if (phase != Off) stopping = true;
}

static bool appendQuoted(char *&out, const char *s) {
    *out++ = '"';
    while (*s) {
        if (*s == '\r' || *s == '\n') return false;
        if (*s == ',' || *s == '\\' || *s == '"') *out++ = '\\';
        *out++ = *s++;
    }
    *out++ = '"';
    *out = 0;
    return true;
}

void SerialC6WiFiInterface::service() {
    if (!_at || phase == Off) return;
    const uint32_t now = millis();
    const uint32_t age = now - since;
    // Bound each pass even when the companion has a large backlog.
    for (int i=0; i<2 && pollSDIO(); ++i) drainLines();
    auto fail = [&]() {
        C6WIFI_LOG("stage %u failed, retries=%u", unsigned(phase), unsigned(retries));
        // Do not inject a cleanup command into an unfinished binary transfer.
        const bool uncertain = (phase==Payload && !waiting) ||
                               (phase==Prompt && waiting && !_got_error);
        const bool retry = wanted && retries < 3 && !uncertain;
        ++retries;
        forceDown();
        stopping = false;
        if (retry) {
            wanted = true;
            step(Cleanup, 1000u << (retries-1));
        }
    };
    if (waiting) {
        const bool timedOut = age >= timeoutMs;
        if (phase == Prompt && _got_prompt && _client_connected) {
            step(Payload);
            return;
        }
        if (phase == Payload && confirmed && _send_queue_len > 0) {
            txHead = (txHead + 1) % FRAME_QUEUE_SIZE;
            --_send_queue_len;
            _last_write_ms = now;
            step(Online);
            return;
        }
        if (phase == Prompt || phase == Payload) {
            if (_got_error || timedOut || !_client_connected) fail();
            return;
        }
        if (!_got_ok && !_got_error && !timedOut) return;
        if (!_got_ok && phase != Cleanup && phase != Leave && phase != Query) {
            fail(); return;
        }
        switch (phase) {
        case Station: step(Query,200); break;
        case Query:
            ipChecks = 0;
            step(_got_ok && sameNetwork ? Address : Join);
            break;
        case Join: step(Address,500); break;
        case Address:
            if (!_ip_addr[0] || !strcmp(_ip_addr,"0.0.0.0")) {
                if (++ipChecks < 3) step(Address,500);
                else fail();
            } else {
                _wifi_connected = true;
                step(Mux);
            }
            break;
        case Mux: step(Server); break;
        case Server:
            if (!_wifi_connected) { fail(); return; }
            _enabled = true;
            retries = 0;
            C6WIFI_LOG("R2.13 WiFi server=1 ip_assigned=1");
            step(Online);
            break;
        case Cleanup:
            if (stopping || !wanted) step(Leave);
            else step(Station);
            break;
        case Leave: {
            bool again = wanted;
            forceDown();
            stopping = false;
            if (again) enable();
            break;
        }
        default: fail(); break;
        }
        return;
    }

    if (stopping && phase != Payload && phase != Cleanup && phase != Leave) {
        _enabled = false;
        dropClient();
        step(Cleanup);
        return;
    }
    if (phase == Online) {
        if (!_wifi_connected) { fail(); return; }
        if (!_client_connected || !_send_queue_len) return;
        step(Prompt);
        return;
    }
    if (age < delayMs) return;

    // Aligned and zero-padded: the P4 SDIO driver rounds writes up to 4 bytes.
    alignas(4) char buf[256] = {};
    int len = 0;
    timeoutMs = 2500;
    switch (phase) {
    case Station: strcpy(buf,"AT+CWMODE=1"); break;
    case Query: sameNetwork=false; strcpy(buf,"AT+CWJAP?"); break;
    case Join: {
        static_assert(2*(sizeof(_ssid)+sizeof(_password))+20 <= sizeof(buf));
        strcpy(buf,"AT+CWJAP=");
        char *p = buf + strlen(buf);
        if (!appendQuoted(p,_ssid)) { fail(); return; }
        *p++ = ',';
        if (!appendQuoted(p,_password)) { fail(); return; }
        timeoutMs=15000;
        break;
    }
    case Address: _ip_addr[0]=0; strcpy(buf,"AT+CIFSR"); break;
    case Mux: strcpy(buf,"AT+CIPMUX=1"); break;
    case Server: snprintf(buf,sizeof(buf),"AT+CIPSERVER=1,%d",_port); break;
    case Cleanup: strcpy(buf,"AT+CIPSERVER=0"); break;
    case Leave: strcpy(buf,"AT+CWQAP"); break;
    case Prompt:
    case Payload: {
        if (!_client_connected || _client_id<0 || !_send_queue_len) { fail(); return; }
        const Frame& f = _send_queue[txHead];
        if (phase == Prompt) {
            snprintf(buf,sizeof(buf),"AT+CIPSEND=%d,%d",_client_id,3+f.len);
        } else {
            static_assert(MAX_FRAME_SIZE+3 <= sizeof(buf));
            buf[0]='>'; buf[1]=char(f.len); buf[2]=0;
            memcpy(buf+3,f.buf,f.len);
            len=3+f.len;
            timeoutMs=5000;
        }
        break;
    }
    default: return;
    }
    if (!len) { strcat(buf,"\r\n"); len=int(strlen(buf)); }
    _got_ok=false; _got_error=false; _got_prompt=false; confirmed=false;
    // With no SDIO credit the driver returns immediately. Only retry
    // unsent commands. Never retransmit an ambiguous payload write.
    int result = meckTrySend(_at,buf,len);
    if (result == 0 && age-delayMs < 1000) return;
    if (result != 1) { fail(); return; }
    waiting = true;
    since = now;
}

bool SerialC6WiFiInterface::isWriteBusy() const {
    return _send_queue_len >= FRAME_QUEUE_SIZE ||
        uint32_t(millis()-_last_write_ms) < WRITE_MIN_INTERVAL_MS;
}

size_t SerialC6WiFiInterface::writeFrame(const uint8_t src[], size_t len) {
    if (!_enabled || !_client_connected || !len || len>MAX_FRAME_SIZE ||
        _send_queue_len>=FRAME_QUEUE_SIZE) return 0;
    Frame& f = _send_queue[(txHead+_send_queue_len)%FRAME_QUEUE_SIZE];
    f.len = uint8_t(len);
    memcpy(f.buf,src,len);
    ++_send_queue_len;
    return len;
}

size_t SerialC6WiFiInterface::checkRecvFrame(uint8_t dest[]) {
    if (!_enabled || !_recv_queue_len) return 0;
    Frame& f = _recv_queue[rxHead];
    memcpy(dest,f.buf,f.len);
    rxHead=(rxHead+1)%FRAME_QUEUE_SIZE;
    --_recv_queue_len;
    return f.len;
}
