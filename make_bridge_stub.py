"""Generate a code-free PE64 module for Wine's documented Unix-call mechanism.
Only a module identity and data section; no existing DLL is patched or copied.
"""
from pathlib import Path
import struct

root = Path(__file__).resolve().parent / 'unixcall-modules'
pe = bytearray(1024)
pe[:2] = b'MZ'
struct.pack_into('<I', pe, 0x3c, 0x80)
pe[0x40:0x40+17] = b'Wine builtin DLL\0'
pe[0x80:0x84] = b'PE\0\0'
struct.pack_into('<HHIIIHH', pe, 0x84, 0x8664, 1, 0, 0, 0, 240, 0x2022)
o = 0x98
struct.pack_into('<H', pe, o, 0x20b)
struct.pack_into('<I', pe, o+8, 512)
struct.pack_into('<Q', pe, o+24, 0x60000000000)
struct.pack_into('<II', pe, o+32, 4096, 512)
struct.pack_into('<HH', pe, o+40, 6, 0)
struct.pack_into('<HH', pe, o+48, 6, 0)
struct.pack_into('<II', pe, o+56, 8192, 512)
struct.pack_into('<HH', pe, o+68, 3, 0x100)
struct.pack_into('<QQQQ', pe, o+72, 1048576, 4096, 1048576, 4096)
struct.pack_into('<I', pe, o+108, 16)
s = o+240
pe[s:s+8] = b'.data\0\0\0'
struct.pack_into('<IIII', pe, s+8, 8, 4096, 512, 512)
struct.pack_into('<I', pe, s+36, 0xc0000040)
(root/'x86_64-windows').mkdir(parents=True, exist_ok=True)
(root/'x86_64-unix').mkdir(parents=True, exist_ok=True)
(root/'x86_64-windows/snapshot_bridge.dll').write_bytes(pe)
print(root)
