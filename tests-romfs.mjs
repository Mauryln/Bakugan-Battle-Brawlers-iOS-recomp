// Run with node --test tests-romfs.mjs. All fixtures are synthetic.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {folder,iso,pack,prepare} from './docs/romfs.mjs'
import {extract} from './docs/self.mjs'

test('folders exclude unrelated files and reject ambiguous dumps', () => {
    const file = {webkitRelativePath:'dump/PS3_GAME/PARAM.SFO'}
    const files = folder([file,{webkitRelativePath:'dump/PS3_UPDATE/UPDATE.PUP'}])
    assert.deepEqual([...files.keys()],['PS3_GAME/PARAM.SFO'])
    assert.throws(()=>folder([file,{webkitRelativePath:'other/PS3_GAME/PARAM.SFO'}]))
})

test('mixed-case game folders use the installer paths and reject ambiguous files', async () => {
    const file = (path,size=1) => ({webkitRelativePath:'dump/ps3_game/UsrDir/'+path,size})
    const arc = file('d00.arc',1891525040)
    const files = folder([arc,file('d00.bin',330640),file('movie/client_16_9.mp4'),file('sound/English/a')])
    files.set('PS3_GAME/PARAM.SFO',new Blob(['BLES00758']))
    assert.equal(files.get('PS3_GAME/USRDIR/D00.ARC'),arc)
    await assert.rejects(prepare(files),/EBOOT.BIN/)
    assert.throws(()=>folder([arc,file('D00.ARC')]),/Duplicate/)
    files.delete('PS3_GAME/USRDIR/D00.BIN')
    await assert.rejects(prepare(files),/D00.BIN/)
})

test('ISO 9660 traversal strips version suffixes and bounds file extents', async () => {
    const data = new Uint8Array(24*2048)
    const d = new DataView(data.buffer)
    const enc = new TextEncoder()
    function entry(at,name,block,length,flags) {
        data[at] = 33+name.length
        d.setUint32(at+2,block,true)
        d.setUint32(at+10,length,true)
        data[at+25] = flags
        data[at+32] = name.length
        data.set(enc.encode(name),at+33)
    }
    data.set(enc.encode('\x01CD001'),16*2048)
    data.set(enc.encode('CD001'),17*2048+1)
    data[17*2048] = 255
    d.setUint16(16*2048+128,2048,true)
    entry(16*2048+156,'\0',18,2048,2)
    entry(18*2048,'ps3_game',19,2048,2)
    entry(19*2048,'param.sfo;1',20,3,0)
    data.set(enc.encode('abc'),20*2048)
    const files = await iso(new Blob([data]))
    assert.equal(await files.get('PS3_GAME/PARAM.SFO').text(),'abc')
    await assert.rejects(iso(new Blob([data.slice(0,20*2048)])))
    await assert.rejects(prepare(files),/BLES00758/)
})

test('DMROMFS1 stores sorted siblings, root ranges and contiguous payloads', async () => {
    const blob = pack(new Map([
        ['PS3_GAME/Z',new Blob(['z'])],
        ['PS3_GAME/A',new Blob(['aa'])]
    ]))
    const d = new DataView(await blob.arrayBuffer())
    assert.equal(await blob.slice(0,8).text(),'DMROMFS1')
    assert.equal(d.getBigUint64(8,true),35n)
    assert.equal(d.getBigUint64(16,true),106n)
    assert.equal(d.getBigUint64(24,true),4n)
    assert.equal(await blob.slice(32,35).text(),'aaz')
    assert.equal(d.getBigUint64(35,true),1n)
    assert.equal(d.getBigUint64(59,true),2n)
    assert.equal(d.getBigUint64(67,true),2n)
    assert.equal(await blob.slice(131).text(),'PS3_GAMEAZ')
    assert.throws(()=>pack(new Map([['PS3_GAME/../bad',new Blob()]])))
})

test('ELF magic alone cannot bypass the runner digest',async () => {
    const bytes = new Uint8Array(7144736)
    bytes.set([127,69,76,70])
    await assert.rejects(extract(new Blob([bytes])),/EBOOT/)
})
