import {iso,folder,prepare} from './romfs.mjs?v=4'

const el = id => document.getElementById(id)
const status = el('status'), link = el('download')
const progress = document.querySelector('progress')
const elf = el('elf')
const hint = el('helper').textContent
let files, extra, source

function message(text, error = false) {
    status.textContent = text
    status.classList.toggle('error',error)
}

function busy(active) {
    for (const button of document.querySelectorAll('button:not(#waiting)')) button.disabled = active
    progress.hidden = !active
    progress.removeAttribute('value')
}

async function refresh(read) {
    stopWatching()
    el('windows').hidden = true
    busy(true)
    for (const item of [link,elf]) {
        if (item.hasAttribute('href')) URL.revokeObjectURL(item.href)
        item.removeAttribute('href')
        item.hidden = true
    }
    el('waiting').hidden = false
    try {
        if (read) {
            files = null
            message('Reading ' + source + '…')
            files = await read()
        }
        if (!files) return message('Select your game source.')
        message('Verifying ' + source + ' and preparing EBOOT.elf…')
        const prepared = await prepare(files,extra)
        const image = prepared.image
        elf.href = URL.createObjectURL(prepared.elf)
        elf.hidden = false
        link.href = URL.createObjectURL(image)
        link.hidden = false
        el('waiting').hidden = true
        link.textContent = 'Download again if needed ↓'
        link.click()
        message(source + ' · ELF verified · Download requested (' + (image.size/1e9).toFixed(2) + ' GB). Keep this tab open until it finishes.')
    } catch (error) {
        if (error.name === 'EncryptedSelf') showWindows()
        message(error.message,error.name !== 'EncryptedSelf' || !!extra)
    } finally {
        busy(false)
    }
}

function picker(button,id,select) {
    const input = el(id)
    el(button).onclick = () => input.click()
    input.onchange = () => {
        if (input.files.length) select(Array.from(input.files))
        input.value = ''
    }
}
picker('iso','disc',([file]) => {
    source = file.name
    refresh(()=>iso(file))
})
picker('folder','tree',list => {
    source = list[0].webkitRelativePath.split('/')[0]
    refresh(()=>folder(list))
})
function attach(file) {
    extra = file
    el('helper').textContent = file ? file.name : hint
    el('clear').hidden = !file
    el('add').hidden = !!file
    refresh()
}
picker('add','aux',([file])=>attach(file))
el('clear').onclick = ()=>attach(null)


// Windows runs the installer. The browser only writes the selected encrypted
// BIN and reads the result after the user runs --extract-elf.
let watch
function stopWatching() {
    clearTimeout(watch)
    watch = undefined
}

function showWindows() {
    el('advanced').open = true
    const manual = !window.showDirectoryPicker
    el('windows').hidden = false
    el('manual').hidden = !manual
    el('setup').hidden = manual
    el('commands').hidden = !manual
    el('commands').querySelector('p').hidden = manual
    if (manual) {
        el('commands').before(el('manual'))
        el('command').textContent = '.\\BakuganSetup.exe --extract-elf --iso "C:\\path\\game.iso" --out ".\\EBOOT.elf"'
    }
}

el('copy').onclick = async () => {
    try {
        await navigator.clipboard.writeText(el('command').textContent)
        el('copy').textContent = 'Copied'
    } catch {
        message('Select the command above and copy it manually.')
    }
}

async function readElf(dir) {
    try {
        const file = await (await dir.getFileHandle('EBOOT.elf')).getFile()
        if (file.size === 7144736) return file
    } catch (error) {
        if (error.name !== 'NotFoundError') throw error
    }
}

function waitForElf(dir) {
    const deadline = Date.now()+5*60*1000
    async function poll() {
        const token = watch
        try {
            const file = await readElf(dir)
            if (watch !== token) return
            if (file) return attach(file)
            if (Date.now() >= deadline) {
                message('Still waiting? Check installer.log, then select the resulting EBOOT.elf with Add file.')
                return
            }
            watch = setTimeout(poll,1200)
        } catch {
            if (watch === token) message('Use Add file to choose the extracted EBOOT.elf.',true)
        }
    }
    watch = setTimeout(poll,1200)
}

el('setup').onclick = async () => {
    busy(true)
    try {
        const dir = await window.showDirectoryPicker({mode:'readwrite'})
        stopWatching()
        el('commands').hidden = true
        const existing = await readElf(dir)
        if (existing) {
            busy(false)
            return attach(existing)
        }
        const exe = await (await dir.getFileHandle('BakuganSetup.exe')).getFile()
        if (exe.size !== 72192 || Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
            await exe.arrayBuffer())), b=>b.toString(16).padStart(2,'0')).join('') !==
            '3df6d8ba7112da565d79523fea88a566d3a76e7a4c28d824dbd69182ff765d54') {
            throw Error('Choose the original Windows v1.5.2.7 installer folder or add an extracted EBOOT.elf.')
        }
        const name = 'Bakugan-iOS-'+crypto.randomUUID()
        const output = await dir.getDirectoryHandle(name,{create:true})
        const game = await output.getDirectoryHandle('PS3_GAME',{create:true})
        const usr = await game.getDirectoryHandle('USRDIR',{create:true})
        const bin = await usr.getFileHandle('EBOOT.BIN',{create:true})
        await files.get('PS3_GAME/USRDIR/EBOOT.BIN').stream().pipeTo(await bin.createWritable())
        el('command').textContent = '.\\BakuganSetup.exe --extract-elf --folder ".\\'+name+'" --out ".\\'+name+'\\EBOOT.elf"'
        el('copy').textContent = 'Copy command'
        el('commands').hidden = false
        message('Waiting for the Windows installer to write EBOOT.elf…')
        waitForElf(output)
    } catch (error) {
        if (error.name !== 'AbortError') message(error.name === 'NotFoundError'
            ? 'BakuganSetup.exe was not found. Select the extracted Windows installer folder.' : error.message,true)
    } finally {
        if (!el('windows').hidden) busy(false)
    }
}
