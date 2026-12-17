"""Shared test decoder for generated NVS fixtures only."""

def decode(data):
    """Independent decoder for new, non-wrapped v2 fixtures and imported keys."""
    names, chunks, result = {}, {}, {}
    for off in range(0, len(data), 4096):
        page = data[off:off+4096]
        i = 0
        while i < 126:
            if (page[32+i//4] >> (2*(i%4))) & 3 != 2:
                i += 1
                continue
            start = 64+32*i
            h = page[start:start+32]
            ns, kind, span, chunk = h[:4]
            assert span and i+span <= 126
            i += span
            key = h[8:24].split(b'\0')[0].decode()
            if ns == 0:
                names[h[24]] = key
                continue
            k = names[ns], key
            if kind in (0x21, 0x42):
                length = int.from_bytes(h[24:26], 'little')
                value = page[start+32:start+32+length]
                if kind == 0x42:
                    chunks[k, chunk] = value
                    continue
            elif kind == 0x48:
                value = b''.join(chunks[k, j] for j in range(h[29], h[29]+h[28]))
                assert len(value) == int.from_bytes(h[24:28], 'little')
            else:
                assert kind in (1, 2)
                value = h[24:24+kind]
            assert k not in result
            result[k] = (kind, value)
    return result
