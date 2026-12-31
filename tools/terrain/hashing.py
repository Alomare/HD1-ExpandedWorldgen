"""Names to the engine's hashes (MurmurHash64A, and its upper half for short names)."""
M = 0xFFFFFFFFFFFFFFFF


def murmur64(s):
    data = s.encode() if isinstance(s, str) else s
    m = 0xC6A4A7935BD1E995
    h = (len(data) * m) & M
    n = len(data) // 8 * 8
    for i in range(0, n, 8):
        k = int.from_bytes(data[i:i + 8], "little") * m & M
        k = (k ^ (k >> 47)) * m & M
        h = (h ^ k) * m & M
    if data[n:]:
        h = (h ^ int.from_bytes(data[n:], "little")) * m & M
    h = (h ^ (h >> 47)) * m & M
    return h ^ (h >> 47)


def hash32(s):
    return murmur64(s) >> 32
