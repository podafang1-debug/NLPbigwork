"""Decode explicitly marked ROT47 HTML blocks, retaining a one-to-one offset map."""
import re
def rot47(s):return ''.join(chr(33+(ord(c)-33+47)%94) if 33<=ord(c)<=126 else c for c in s)
def recover_rot47_blocks(text):
    count=0
    def replace(m):
        nonlocal count
        count+=1;return rot47(m.group())
    result=re.sub(r'kAm.*?k\^Am',replace,text,flags=re.S)
    assert len(result)==len(text)
    return result,count
