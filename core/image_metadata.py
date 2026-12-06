"""Local, lossless metadata removal for common compressed containers.

Never keep an unknown metadata-bearing container structure by guessing. Callers
verify the complete decoded oriented pixels before publishing any output.
"""
import struct
import zlib
from .errors import OutputError


def _invalid():
    raise OutputError('This image container cannot be stripped safely without changing pixels.')


def strip_jpeg(data):
    # Walk every marker, including between progressive scans. Keep only coding
    # tables/frames/scans, minimal JFIF and Adobe color-transform markers.
    if not data.startswith(b'\xff\xd8'): _invalid()
    out = bytearray(data[:2]); p = 2; scanning = False
    while p < len(data):
        if scanning:
            start = p
            while True:
                p = data.find(b'\xff', p)
                if p < 0 or p+1 >= len(data): _invalid()
                q=p+1
                while q<len(data) and data[q]==255: q+=1
                if q==len(data): _invalid()
                if data[q]==0 or 0xd0<=data[q]<=0xd7:
                    p=q+1; continue
                break
            out.extend(data[start:p]); scanning=False
        if data[p]!=255: _invalid()
        q=p+1
        while q<len(data) and data[q]==255: q+=1
        if q>=len(data): _invalid()
        marker=data[q]; p=q+1
        if marker==0xd9:
            out.extend(b'\xff\xd9'); return bytes(out)
        if marker in (0,0xd8) or 0xd0<=marker<=0xd7: _invalid()
        if p+2>len(data): _invalid()
        n=int.from_bytes(data[p:p+2],'big'); end=p+n
        if n<2 or end>len(data): _invalid()
        payload=data[p+2:end]
        if marker==0xe0 and payload.startswith(b'JFIF\0') and len(payload)>=14:
            # Discard embedded thumbnails and arbitrary trailing text.
            payload=payload[:12]+b'\0\0'; out.extend(b'\xff\xe0'+(len(payload)+2).to_bytes(2,'big')+payload)
        elif marker==0xee and payload.startswith(b'Adobe') and len(payload)>=12:
            out.extend(b'\xff\xee\x00\x0e'+payload[:12])
        elif marker in (0xc0,0xc1,0xc2,0xc3,0xc4,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcc,0xcd,0xce,0xcf,0xda,0xdb,0xdd,0xdc):
            out.extend(bytes((255,marker))+data[p:end])
        elif not (0xe0<=marker<=0xef or marker==0xfe): _invalid()
        p=end
        if marker==0xda: scanning=True
    _invalid()


def strip_webp(data):
    if len(data)<12 or data[:4]!=b'RIFF' or data[8:12]!=b'WEBP': _invalid()
    end=int.from_bytes(data[4:8],'little')+8
    if end>len(data): _invalid()
    out=bytearray(b'WEBP'); p=12
    while p<end:
        if p+8>end: _invalid()
        tag=data[p:p+4]; n=int.from_bytes(data[p+4:p+8],'little'); q=p+8+n
        if q+(n%2)>end: _invalid()
        payload=data[p+8:q]
        if tag==b'VP8X':
            if n!=10 or payload[0]&2: _invalid()
            payload=bytes((payload[0]&~0x2c,))+payload[1:]
        if tag in (b'VP8X',b'VP8 ',b'VP8L',b'ALPH'):
            out.extend(tag+len(payload).to_bytes(4,'little')+payload+b'\0'*(len(payload)%2))
        elif tag not in (b'EXIF',b'XMP ',b'ICCP'): _invalid()
        p=q+n%2
    return b'RIFF'+len(out).to_bytes(4,'little')+out


def strip_png(data):
    signature=b'\x89PNG\r\n\x1a\n'
    if not data.startswith(signature): _invalid()
    out=bytearray(signature); p=8
    while p<len(data):
        if p+12>len(data): _invalid()
        n=int.from_bytes(data[p:p+4],'big'); tag=data[p+4:p+8]; end=p+n+12
        if end>len(data): _invalid()
        payload=data[p+8:end-4]
        if zlib.crc32(tag+payload)!=int.from_bytes(data[end-4:end],'big'): _invalid()
        if tag in (b'IHDR',b'PLTE',b'IDAT',b'IEND',b'tRNS'):
            out.extend(data[p:end])
        elif tag in (b'acTL',b'fcTL',b'fdAT') or not tag[0]&32: _invalid()
        if tag==b'IEND': return bytes(out)
        p=end
    _invalid()


# ISO-BMFF still-image metadata. Retain only recognized image items and their
# structural properties; erase every unused byte in mdat/idat, not merely the
# metadata references. Box offsets remain fixed by padding the rebuilt meta.
# Unknown layouts are rejected, not treated as successfully cleaned.
def _boxes(data,start,end):
    while start<end:
        if start+8>end: _invalid()
        n,tag=struct.unpack_from('>I4s',data,start)
        if n<8 or start+n>end: _invalid()
        yield tag,start,start+8,start+n
        start+=n


def _box(tag,payload):
    return struct.pack('>I4s',len(payload)+8,tag)+payload


def _uint(data,p,n,end):
    if n<0 or p+n>end: _invalid()
    return int.from_bytes(data[p:p+n],'big'),p+n


def _locs(data,s,e):
    version=data[s]; p=s+4
    if version not in (0,1,2) or p+2>e: _invalid()
    off,ln=data[p]>>4,data[p]&15; base,idx=data[p+1]>>4,data[p+1]&15; p+=2
    if version==0: idx=0
    if max(off,ln,base,idx)>8 or not ln: _invalid()
    count_width=4 if version==2 else 2
    count,p=_uint(data,p,count_width,e); prefix=data[s:p-count_width]; rows=[]; total_extents=0
    if count>10000: _invalid()
    for _ in range(count):
        start=p; ident,p=_uint(data,p,count_width,e); method=0
        if version: method,p=_uint(data,p,2,e)
        ref,p=_uint(data,p,2,e); base_offset,p=_uint(data,p,base,e); ext_count,p=_uint(data,p,2,e)
        total_extents+=ext_count
        if ref or method not in (0,1) or total_extents>10000: _invalid()
        extents=[]
        for _ in range(ext_count):
            if idx: _,p=_uint(data,p,idx,e)
            offset,p=_uint(data,p,off,e); length,p=_uint(data,p,ln,e)
            if not length: _invalid()
            extents.append((method,base_offset+offset,length))
        rows.append((ident,data[start:p],extents))
    if p!=e: _invalid()
    return prefix,count_width,rows


def strip_bmff(data):
    tops=list(_boxes(data,0,len(data)))
    if any(tag not in (b'ftyp',b'meta',b'mdat',b'free',b'skip') for tag,*_ in tops): _invalid()
    metas=[b for b in tops if b[0]==b'meta']
    if len(metas)!=1: _invalid()
    _,mstart,ms,me=metas[0]; children=list(_boxes(data,ms+4,me))
    allowed={b'hdlr',b'pitm',b'iloc',b'iinf',b'iref',b'iprp',b'idat',b'free',b'skip'}
    if any(tag not in allowed for tag,*_ in children): _invalid()
    by={tag:(s,p,e) for tag,s,p,e in children}
    if any(tag not in by for tag in (b'iinf',b'iloc',b'pitm',b'iprp',b'hdlr')): _invalid()
    if len(by)!=len(children): _invalid()
    _,s,e=by[b'iinf']; ver=data[s]; width=2 if ver==0 else 4
    if ver not in (0,1): _invalid()
    count,p=_uint(data,s+4,width,e); infos=list(_boxes(data,p,e))
    if count!=len(infos): _invalid()
    retained=set(); removed=set(); entries=[]
    for tag,_,a,b in infos:
        if tag!=b'infe' or data[a] not in (2,3): _invalid()
        iw=2 if data[a]==2 else 4
        ident,q=_uint(data,a+4,iw,b); protection,q=_uint(data,q,2,b)
        typ=data[q:q+4]
        if protection or ident in retained or ident in removed: _invalid()
        if typ in (b'av01',b'hvc1',b'hev1',b'grid',b'iovl',b'iden'):
            retained.add(ident); entries.append(_box(b'infe',data[a:q+4]+b'\0'))
        elif typ in (b'Exif',b'mime',b'uri '): removed.add(ident)
        else: _invalid()
    _,s,e=by[b'pitm']; primary,_=_uint(data,s+4,2 if data[s]==0 else 4,e)
    if primary not in retained: _invalid()
    _,s,e=by[b'iloc']; prefix,lw,rows=_locs(data,s,e)
    ids=[i for i,_,_ in rows]
    if len(ids)!=len(set(ids)) or set(ids)!=retained|removed: _invalid()
    locations=[]; keep_rows=[]
    idat=by.get(b'idat')
    # Validate every extent, including metadata, and reject overlap of an image
    # extent with a metadata extent (would make privacy impossible to verify).
    mdats=[(p,e) for tag,_,p,e in tops if tag==b'mdat']
    dropped=[]
    for ident,row,exts in rows:
        for method,offset,n in exts:
            if method==1:
                if not idat: _invalid()
                offset+=idat[1]; ranges=[(idat[1],idat[2])]
            else: ranges=mdats
            if not any(a<=offset and offset+n<=b for a,b in ranges): _invalid()
            (locations if ident in retained else dropped).append((offset,offset+n))
        if ident in retained: keep_rows.append(row)
    if any(a<d and c<b for a,b in locations for c,d in dropped): _invalid()
    replacements={b'iinf':_box(b'iinf',data[by[b'iinf'][1]:by[b'iinf'][1]+4]+len(entries).to_bytes(width,'big')+b''.join(entries)),
                  b'iloc':_box(b'iloc',prefix+len(keep_rows).to_bytes(lw,'big')+b''.join(keep_rows))}
    if b'iref' in by:
        _,s,e=by[b'iref']; v=data[s]; iw=2 if v==0 else 4
        if v not in (0,1): _invalid()
        refs=[]
        for tag,start,p,end in _boxes(data,s+4,e):
            src,p=_uint(data,p,iw,end); n,p=_uint(data,p,2,end); targets=[]
            for _ in range(n):
                dst,p=_uint(data,p,iw,end); targets.append(dst)
            if p!=end or src not in retained|removed or any(t not in retained|removed for t in targets): _invalid()
            if src in removed or any(t in removed for t in targets):
                if tag!=b'cdsc': _invalid()
            elif tag in (b'auxl',b'dimg',b'thmb',b'prem',b'cdsc'): refs.append(data[start:end])
            else: _invalid()
        replacements[b'iref']=_box(b'iref',data[s:s+4]+b''.join(refs)) if refs else b''
    # Reject unrecognized property layouts instead of retaining arbitrary text.
    _,s,e=by[b'iprp']; properties=list(_boxes(data,s,e))
    for tag,_,p,end in properties:
        if tag==b'ipco':
            for prop,_,a,b in _boxes(data,p,end):
                if prop not in (b'ispe',b'pixi',b'av1C',b'hvcC',b'colr',b'auxC',b'clap',b'irot',b'imir',b'pasp',b'a1lx',b'a1op',b'lsel',b'clli',b'mdcv'): _invalid()
                if prop==b'colr' and data[a:a+4]!=b'nclx': _invalid() # ICC can carry text.
                if prop==b'auxC' and data[a+4:b] not in (b'urn:mpeg:mpegB:cicp:systems:auxiliary:alpha\0',b'urn:mpeg:hevc:2015:auxid:1\0'): _invalid()
        elif tag==b'ipma':
            v=data[p]; flags=int.from_bytes(data[p+1:p+4],'big'); iw=2 if v==0 else 4; aw=2 if flags&1 else 1
            if v not in (0,1): _invalid()
            count,q=_uint(data,p+4,4,end)
            for _ in range(count):
                ident,q=_uint(data,q,iw,end); n,q=_uint(data,q,1,end)
                if ident not in retained: _invalid()
                _,q=_uint(data,q,n*aw,end)
            if q!=end: _invalid()
        else: _invalid()
    # Clean the handler name. It is informational, not image content.
    _,s,e=by[b'hdlr']
    if e-s<24: _invalid()
    replacements[b'hdlr']=_box(b'hdlr',data[s:s+24]+b'\0')
    # idat offsets are relative to its payload; moving idat would not change
    # method-1 offsets, but we keep its length and payload mapping intact.
    if idat:
        _,s,e=idat; payload=bytearray(e-s)
        for a,b in locations:
            if s<=a and b<=e: payload[a-s:b-s]=data[a:b]
        replacements[b'idat']=_box(b'idat',payload)
    body=bytearray(data[ms:ms+4])
    for tag,start,p,end in children:
        if tag in (b'free',b'skip'): continue
        body.extend(replacements.get(tag,data[start:end]))
    spare=me-mstart-8-len(body)
    # For tiny shrinkage, pad the handler with zero bytes instead of a short box.
    if 0<spare<8:
        old=replacements[b'hdlr']; new=_box(b'hdlr',old[8:]+b'\0'*spare)
        body=bytearray(data[ms:ms+4])
        for tag,start,p,end in children:
            if tag in (b'free',b'skip'): continue
            body.extend(new if tag==b'hdlr' else replacements.get(tag,data[start:end]))
        spare=0
    if spare<0: _invalid()
    if spare: body.extend(_box(b'free',b'\0'*(spare-8)))
    out=bytearray(data); out[mstart:me]=_box(b'meta',body)
    for tag,start,p,end in tops:
        if tag in (b'mdat',b'free',b'skip'):
            out[p:end]=b'\0'*(end-p)
            if tag==b'mdat':
                for a,b in locations:
                    if p<=a and b<=end: out[a:b]=data[a:b]
    return bytes(out)


def bmff_is_eight_bit(data):
    """Conservative fallback check: don't re-encode unknown/high bit depth."""
    try:
        depths=[]
        for tag,_,s,e in _boxes(data,0,len(data)):
            if tag!=b'meta': continue
            for tag,_,s,e in _boxes(data,s+4,e):
                if tag!=b'iprp': continue
                for tag,_,s,e in _boxes(data,s,e):
                    if tag!=b'ipco': continue
                    for tag,_,s,e in _boxes(data,s,e):
                        if tag!=b'pixi': continue
                        if e-s<6 or e-s!=5+data[s+4]: return False
                        depths.extend(data[s+5:e])
        return bool(depths) and all(depth==8 for depth in depths)
    except (OutputError,IndexError,struct.error):
        return False
