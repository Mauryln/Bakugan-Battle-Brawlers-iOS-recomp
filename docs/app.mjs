import {iso,folder,prepare} from './romfs.mjs'

const el = id => document.getElementById(id)
const status = el('status'), save = el('save'), link = el('download')
const progress = document.querySelector('progress')
const hint = el('helper').textContent
let files, image, extra, source

function message(text, error = false) {
    status.textContent = text
    status.classList.toggle('error',error)
}

function busy(active) {
    for (const button of document.querySelectorAll('button')) button.disabled = active
    progress.hidden = !active
    progress.removeAttribute('value')
    save.disabled = active || !image
}

async function refresh(read) {
    busy(true)
    if (link.hasAttribute('href')) URL.revokeObjectURL(link.href)
    link.removeAttribute('href')
    link.hidden = true
    save.hidden = false
    image = null
    try {
        if (read) {
            files = null
            message('Reading ' + source + '…')
            files = await read()
        }
        if (!files) return message('Select your game source.')
        message('Verifying ' + source + ' and preparing EBOOT.elf…')
        image = await prepare(files,extra)
        message(source + ' · ELF verified · ' + (image.size/1e9).toFixed(2) + ' GB ready')
        if (!window.showSaveFilePicker) {
            link.href = URL.createObjectURL(image)
            link.hidden = false
            save.hidden = true
        }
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

save.onclick = async () => {
    busy(true)
    let writer
    try {
        const handle = await window.showSaveFilePicker({suggestedName:'romfs.img'})
        writer = await handle.createWritable()
        let written = 0
        progress.max = image.size
        await image.stream().pipeThrough(new TransformStream({
            transform(chunk,controller) {
                written += chunk.length
                progress.value = written
                message('Saving romfs.img · ' + Math.floor(written/image.size*100) + '%')
                controller.enqueue(chunk)
            }
        })).pipeTo(writer)
        message('Saved ' + handle.name + '. Copy it to the app in Files.')
    } catch (error) {
        message(error.name === 'AbortError' ? 'Save cancelled. You can try again.' : error.message,true)
    } finally {
        busy(false)
    }
}
