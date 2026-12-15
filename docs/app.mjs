import {iso,folder,prepare} from './romfs.mjs?v=2'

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
        message(source + ' · ELF verified · ' + (image.size/1e9).toFixed(2) + ' GB ready')
        link.href = URL.createObjectURL(image)
        link.hidden = false
        el('waiting').hidden = true
    } catch (error) {
        message(error.message,true)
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
