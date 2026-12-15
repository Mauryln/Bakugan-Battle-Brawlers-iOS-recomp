import {extract} from './self.mjs?v=4'

const sector = 2048
const root = 'PS3_GAME'
const usr = root + '/USRDIR/'
const skip = new Set(['.DS_Store','Thumbs.db','.listing','desktop.ini','__MACOSX'])
const check = (ok, msg = 'Invalid ISO directory or truncated disc image.') => {
    if (!ok) throw Error(msg)
}

// Joliet can preserve lowercase asset names. Match the installer's uppercase
// layout for both sources. prepare() restores the runner's exact EBOOT.elf name.
function assetName(name) {
    return name.replace(/[a-z]/g, c => c.toUpperCase())
}

export function folder(files) {
    const result = new Map()
    const roots = new Set()
    for (const file of files) {
        const parts = file.webkitRelativePath.split('/')
        const index = parts.findIndex(part => assetName(part) === root)
        if (index < 0 || parts.some(p => skip.has(p))) continue
        roots.add(parts.slice(0,index).join('/'))
        check(roots.size === 1, 'Choose just one PS3_GAME folder.')
        const path = assetName(parts.slice(index).join('/'))
        check(!result.has(path), 'Duplicate game file after case normalization: ' + path)
        result.set(path,file)
    }
    return result
}

export async function iso(file) {
    async function read(at, length) {
        check(at+length <= file.size)
        return new DataView(await file.slice(at,at+length).arrayBuffer())
    }
    const ascii = new TextDecoder()
    let descriptor, joliet = false
    for (let i=16; i<64; i++) {
        const d = await read(i*sector,sector)
        check(ascii.decode(new Uint8Array(d.buffer,1,5)) === 'CD001',
            'Choose a decrypted ISO 9660 disc image or the extracted PS3_GAME folder.')
        const type = d.getUint8(0)
        if (type === 255) break
        if (type === 1) descriptor = d
        if (type === 2 && d.getUint16(88) === 0x252f) {
            descriptor = d
            joliet = true
            break
        }
    }
    check(descriptor && descriptor.getUint16(128,true) === sector)
    const decoder = joliet ? new TextDecoder('utf-16be',{fatal:true}) : ascii
    const result = new Map(), visited = new Set()
    let budget = 32*1024*1024
    async function walk(parent, record, dir) {
        const addr = (parent.getUint32(record+2,true)+parent.getUint8(record+1))*sector
        const length = parent.getUint32(record+10,true)
        budget -= length
        check(!visited.has(addr) && budget >= 0 && dir.split('/').length < 32)
        visited.add(addr)
        const d = await read(addr,length)
        let pending = null
        for (let p=0; p<length;) {
            const n = d.getUint8(p)
            if (!n) {
                p += sector-p%sector
                continue
            }
            const i = p
            p += n
            const chars = d.getUint8(i+32)
            check(p <= length && chars > 0 && 33+chars <= n)
            if (chars === 1 && d.getUint8(i+33) <= 1) continue
            const raw = decoder.decode(new Uint8Array(d.buffer,i+33,chars)).replace(/;\d+$/,'').replace(/\.$/,'')
            const name = assetName(raw)
            if ((!dir && name !== root) || skip.has(raw)) continue
            const path = dir ? dir+'/'+name : name
            const flags = d.getUint8(i+25)
            check(!pending || pending.path === path)
            if (flags & 2) {
                await walk(d,i,path)
                continue
            }
            const start = (d.getUint32(i+2,true)+d.getUint8(i+1))*sector
            const end = start+d.getUint32(i+10,true)
            check(end <= file.size && !result.has(path) && result.size < 100000)
            pending ??= {path, parts:[]}
            pending.parts.push(file.slice(start,end))
            if (!(flags & 128)) {
                result.set(path,new Blob(pending.parts))
                pending = null
            }
        }
        check(!pending)
    }
    await walk(descriptor,156,'')
    check(result.size, 'PS3_GAME was not found at the disc root.')
    return result
}

export async function prepare(files, extra) {
    const sfo = files.get(root+'/PARAM.SFO')
    check(sfo && sfo.size < 1024*1024 && (await sfo.text()).includes('BLES00758'),
        'Select a BLES00758 (Europe) PS3_GAME folder or ISO with PARAM.SFO. Disc sectors must be decrypted.')
    for (const [name,size] of [['D00.ARC',1891525040],['D00.BIN',330640]]) {
        const file = files.get(usr+name)
        check(file, 'Missing ' + usr + name + '. Select the complete European dump.')
        check(file.size === size, name + ' has ' + file.size + ' bytes. Expected ' + size + ' for BLES00758.')
    }
    check(files.has(usr+'MOVIE/CLIENT_16_9.MP4'), 'Missing ' + usr + 'MOVIE/CLIENT_16_9.MP4.')
    check(Array.from(files.keys()).some(k=>k.startsWith(usr+'SOUND/ENGLISH/')),
        'Missing English audio under ' + usr + 'SOUND/ENGLISH/.')
    const isVault = extra && /\.cs$/i.test(extra.name)
    if (isVault) check(extra.size < 1024*1024, 'Select a small local key_vault.cs file.')
    const elf = usr+'EBOOT.elf'
    const upper = usr+'EBOOT.ELF'
    const bin = files.get(usr+'EBOOT.BIN')
    const input = (isVault ? bin : extra) || files.get(elf) || files.get(upper) || bin
    check(input, 'Missing USRDIR/EBOOT.BIN. Select your EBOOT.elf below.')
    const verified = await extract(input,isVault ? await extra.text() : '')
    const ready = new Map(files)
    ready.delete(upper)
    ready.set(elf,verified)
    return {image:pack(ready), elf:verified}
}

// DMROMFS1 uses breadth-first directory ranges and raw UTF-8 byte ordering.
export function pack(files) {
    const encoder = new TextEncoder()
    const tree = new Map()
    for (const [path,file] of files) {
        let dir = tree
        const parts = path.split('/')
        check(parts[0] === root && parts.length > 1 && parts.length <= 32)
        for (const name of parts) {
            check(name && !/[/\\\0]/.test(name) && name !== '.' && name !== '..' && dir instanceof Map)
            check(!dir.file)
            if (!dir.has(name)) dir.set(name,new Map())
            dir = dir.get(name)
        }
        check(dir instanceof Map && !dir.size)
        dir.file = file
    }
    const entries = [{name:new Uint8Array(),dir:tree}]
    const parts = []
    let pos = 32, pool = 0
    for (const entry of entries) {
        if (entry.dir.file) {
            entry.a = pos
            entry.b = entry.dir.file.size
            pos += entry.b
            parts.push(entry.dir.file)
        } else {
            const kids = Array.from(entry.dir,([key,dir]) => ({name:encoder.encode(key),dir}))
            kids.sort((x,y) => {
                for (let i=0; i<Math.min(x.name.length,y.name.length); i++) {
                    if (x.name[i] !== y.name[i]) return x.name[i]-y.name[i]
                }
                return x.name.length-y.name.length
            })
            entry.a = entries.length
            entry.b = kids.length
            for (const child of kids) entries.push(child)
        }
        pool += entry.name.length
    }
    const index = new Uint8Array(24*entries.length+pool)
    const d = new DataView(index.buffer)
    let offset = 0
    entries.forEach(({a,b,name,dir},i) => {
        const p = 24*i
        d.setBigUint64(p,BigInt(a),true)
        d.setBigUint64(p+8,BigInt(b),true)
        d.setUint32(p+16,offset,true)
        d.setUint16(p+20,name.length,true)
        d.setUint8(p+22,dir.file ? 1 : 0)
        index.set(name,24*entries.length+offset)
        offset += name.length
    })
    const header = new Uint8Array(32)
    header.set(encoder.encode('DMROMFS1'))
    const h = new DataView(header.buffer)
    h.setBigUint64(8,BigInt(pos),true)
    h.setBigUint64(16,BigInt(index.length),true)
    h.setBigUint64(24,BigInt(entries.length),true)
    return new Blob([header,...parts,index],{type:'application/octet-stream'})
}
