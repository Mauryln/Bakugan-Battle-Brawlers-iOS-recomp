// Browser port of BakuganInstaller/SelfExtract.cs. Only accept the iOS runner's ELF.
const size = 7144736
const digest = '2bfd1732128fa58cfbc2f1c76b46f78dfc97c0ac9bc87a2f9176bf005a06aba1'
const invalid = 'Invalid or unsupported EBOOT. Use the European BLES00758 disc dump.'
const check = condition => { if (!condition) throw Error(invalid) }
const view = bytes => new DataView(bytes.buffer, bytes.byteOffset, bytes.length)
const offset = (v, at) => Number(v.getBigUint64(at))

async function matches(bytes) {
    if (bytes.length !== size) return false
    const hash = await crypto.subtle.digest('SHA-256', bytes)
    return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, '0')).join('') === digest
}

async function ctr(bytes, raw, counter) {
    const key = await crypto.subtle.importKey('raw', raw, 'AES-CTR', false, ['decrypt'])
    return new Uint8Array(await crypto.subtle.decrypt({name:'AES-CTR', counter, length:128}, key, bytes))
}

async function metadata(bytes, source, type, rev) {
    // Parse only literal arrays in the installer's local vault. Never execute C#.
    const pattern = /selfType\s*==\s*(0x[\da-f]+|\d+)\s*&&\s*keyRev\s*==\s*(0x[\da-f]+|\d+)\s*\)\s*\{\s*erk\s*=\s*new\s+byte\[\]\s*\{([^}]*)\};\s*riv\s*=\s*new\s+byte\[\]\s*\{([^}]*)\}/gi
    const entry = [...source.matchAll(pattern)].find(m => Number(m[1]) === type && Number(m[2]) === rev)
    if (!entry) {
        const error = Error(source ? 'The selected vault does not match this SELF (type ' + type +
            ', revision 0x' + rev.toString(16) + ').' : 'Use BakuganSetup.exe above to decrypt EBOOT.BIN, or add your existing EBOOT.elf.')
        error.name = 'EncryptedSelf'
        throw error
    }
    const array = s => Uint8Array.from(s.match(/0x[\da-f]{2}/gi) || [], Number)
    const raw = array(entry[3]), iv = array(entry[4])
    check(raw.length === 32 && iv.length === 16 && bytes.length >= 96)
    const key = await crypto.subtle.importKey('raw',raw,'AES-CBC',false,['encrypt','decrypt'])
    // Web Crypto strips PKCS#7. Append the encrypted padding block for unpadded CBC.
    const pad = await crypto.subtle.encrypt({name:'AES-CBC',iv:bytes.slice(48,64)}, key, new Uint8Array())
    const block = bytes.slice(0,80)
    block.set(new Uint8Array(pad),64)
    const info = new Uint8Array(await crypto.subtle.decrypt({name:'AES-CBC',iv},key,block))
    if (info.slice(16,32).some(Boolean) || info.slice(48).some(Boolean)) throw Error('Wrong SELF key or damaged header.')
    return ctr(bytes.subarray(64),info.slice(0,16),info.slice(32,48))
}

export async function extract(file, vault = '') {
    check(file && file.size <= 32*1024*1024 && file.size >= 112)
    const bytes = new Uint8Array(await file.arrayBuffer())
    if (await matches(bytes)) return new Blob([bytes])
    const v = view(bytes)
    check(v.getUint32(0) === 0x53434500 && v.getUint16(10) === 1)
    const elf = offset(v,48), ph = offset(v,56), sh = offset(v,64), si = offset(v,72)
    check(v.getUint32(elf) === 0x7f454c46 && offset(v,24) <= size)
    const step = v.getUint16(elf+54), count = v.getUint16(elf+56)
    const sections = v.getUint16(elf+58)*v.getUint16(elf+60)
    check(step >= 56 && count > 0 && count < 128 && ph+step*count <= bytes.length)
    const out = new Uint8Array(size)
    function headers() {
        out.fill(0)
        out.set(bytes.subarray(elf,elf+64))
        out.set(bytes.subarray(ph,ph+step*count),offset(v,elf+32))
        if (sections && sh+sections <= bytes.length)
            out.set(bytes.subarray(sh,sh+sections),offset(v,elf+40))
    }
    async function copy(i,start,len,compressed,keys) {
        check(i < count && start+len <= bytes.length)
        const pos = offset(v,ph+i*step+8), n = offset(v,ph+i*step+32)
        if (!n || !len) return
        check(pos+n <= size)
        let data = bytes.subarray(start,start+len)
        if (keys) data = await ctr(data,...keys)
        if (compressed === 2) {
            const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate'))
            let written = 0
            for await (const chunk of stream) {
                check(written+chunk.length <= n)
                out.set(chunk,pos+written)
                written += chunk.length
            }
            check(written === n)
        } else {
            check(data.length >= n)
            out.set(data.subarray(0,n),pos)
        }
    }
    // A verified digest is stronger than the installer's plaintext entropy heuristic.
    const rev = v.getUint16(8)
    try {
        headers()
        for (let i=0; i<count; i++) {
            const p = si+i*32
            if (offset(v,p)) await copy(i,offset(v,p),offset(v,p+8),v.getUint32(p+16))
        }
        if (await matches(out)) return new Blob([out])
    } catch (error) {
        if (rev === 0x8000) throw error
    }
    check(rev !== 0x8000 && offset(v,16) <= bytes.length)
    headers()
    const body = await metadata(bytes.subarray(v.getUint32(12)+32,offset(v,16)),vault,
        v.getUint32(offset(v,40)+12),rev)
    const m = view(body), total = m.getUint32(12), keys = m.getUint32(16), base = 32+48*total
    check(total <= 256 && base+keys*16 <= body.length)
    function key(i) {
        check(i < keys)
        return body.slice(base+i*16,base+i*16+16)
    }
    for (let p=32; p<base; p+=48) {
        if (m.getUint32(p+16) !== 2) continue
        const pair = m.getUint32(p+32) === 3 ? [key(m.getUint32(p+36)),key(m.getUint32(p+40))] : null
        await copy(m.getUint32(p+20),offset(m,p),offset(m,p+8),m.getUint32(p+44),pair)
    }
    check(await matches(out))
    return new Blob([out])
}
