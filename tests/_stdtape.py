# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Independent PET tape decoder written from the published tape format
(short/medium/long waves; a byte = long+medium marker, 8 bits
0 = short+medium, 1 = medium+short, then an odd-parity bit), NOT from
the emulator's own cassette law.  Used to check .TAP output."""
def classify(w):
    return 'S' if w < 432 else ('M' if w < 592 else ('L' if w < 900 else 'P'))
def decode_bytes(waves):
    k=[classify(w) for w in waves]; out=[]; i=0
    while i < len(k)-20:
        if k[i]=='L' and k[i+1]=='M':
            bits=[]; ok=True
            for j in range(9):
                a,b=k[i+2+2*j],k[i+3+2*j]
                if (a,b)==('S','M'): bits.append(0)
                elif (a,b)==('M','S'): bits.append(1)
                else: ok=False; break
            if ok:
                v=sum(b<<n for n,b in enumerate(bits[:8]))
                out.append((v, (sum(bits[:8])+bits[8])%2==1))
                i+=20; continue
        i+=1
    return out
