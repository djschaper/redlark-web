import { describe, expect, it } from 'vitest'
import { FolderSaveStopped, FolderStore, hashText, removeFile, safeFolderName, writeFile, type LibraryLayout } from './folder'

// Files written to any MemoryFolder, to tell which writes a save skipped.
let writes = 0

// A folder in memory, with the parts of FileSystemDirectoryHandle that folder.ts uses.
class MemoryFolder {
  readonly kind = 'directory'
  folders = new Map<string, MemoryFolder>()
  files = new Map<string, Blob>()
  readonly name: string
  constructor(name = 'Redlark') {
    this.name = name
  }

  async getDirectoryHandle(name: string, options?: { create?: boolean }) {
    let dir = this.folders.get(name)
    if (!dir) {
      if (!options?.create) throw new DOMException('missing', 'NotFoundError')
      dir = new MemoryFolder(name)
      this.folders.set(name, dir)
    }
    return dir
  }

  async getFileHandle(name: string, options?: { create?: boolean }) {
    if (!this.files.has(name) && !options?.create) throw new DOMException('missing', 'NotFoundError')
    return {
      getFile: async () => new File([this.files.get(name) ?? new Blob([])], name),
      createWritable: async () => {
        const chunks: BlobPart[] = []
        const stream = new WritableStream({
          write: (chunk) => void chunks.push(chunk),
          close: () => {
            writes++
            this.files.set(name, new Blob(chunks))
          },
        })
        return Object.assign(stream, {
          write: async (data: BlobPart) => {
            const w = stream.getWriter()
            await w.write(data)
            w.releaseLock()
          },
        })
      },
    }
  }

  async *values() {
    for (const [name] of this.files) yield { kind: 'file' as const, name }
    for (const [name] of this.folders) yield { kind: 'directory' as const, name }
  }

  async removeEntry(name: string) {
    const dir = this.folders.get(name)
    if (dir && (dir.files.size || dir.folders.size)) throw new DOMException('not empty', 'InvalidModificationError')
    if (!this.folders.delete(name) && !this.files.delete(name)) throw new DOMException('missing', 'NotFoundError')
  }

  /** Every file's path, sorted. */
  paths(prefix = ''): string[] {
    const out = [...this.files.keys()].map((f) => prefix + f)
    for (const [name, dir] of this.folders) out.push(...dir.paths(`${prefix}${name}/`))
    return out.sort()
  }

  async text(path: string): Promise<string> {
    const names = path.split('/')
    let dir: MemoryFolder = this
    for (const n of names.slice(0, -1)) dir = dir.folders.get(n)!
    return dir.files.get(names[names.length - 1])!.text()
  }
}

const asHandle = (f: MemoryFolder) => f as unknown as FileSystemDirectoryHandle
const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })

describe('folder names', () => {
  it('drops characters folders cannot have', () => {
    expect(safeFolderName('Grace: "Sunday" / Youth?')).toBe('Grace Sunday  Youth')
    expect(safeFolderName('...')).toBe('Untitled')
  })

  it("gives libraries with the same name their own folders, and keeps out of the user's own", async () => {
    const root = new MemoryFolder()
    await writeFile(asHandle(root), 'Youth/Songs/Their own song', 'x') // an OpenSong folder of the user's
    const store = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    const libs = [
      { id: 'a', name: 'Grace Church' },
      { id: 'b', name: 'grace church' },
      { id: 'c', name: 'Youth' },
    ]
    expect(await store.folderNames(libs)).toEqual({ a: 'Grace Church', b: 'grace church (2)', c: 'Youth (2)' })
    // Once written, a library keeps its folder; a renamed one gets a new folder.
    await store.writeTexts('c', 'Youth (2)', [{ file: 'Songs/A', text: '1' }])
    expect((await store.folderNames(libs)).c).toBe('Youth (2)')
    expect((await store.folderNames([{ id: 'c', name: 'Teens' }])).c).toBe('Teens')
  })
})

describe('FolderStore', () => {
  it('keeps answers as files and reads them back', async () => {
    const root = new MemoryFolder()
    const store = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    await store.put('/api/libraries/L/songs/S', json({ id: 'S', title: 'Amazing Grace' }))
    const back = await store.match('https://redlark.test/api/libraries/L/songs/S')
    expect(await back!.json()).toEqual({ id: 'S', title: 'Amazing Grace' })
    expect(back!.headers.get('content-type')).toBe('application/json')
    expect((await store.keys()).map((r) => new URL(r.url).pathname)).toEqual(['/api/libraries/L/songs/S'])
    expect(await store.match('/api/libraries/L/songs/other')).toBeUndefined()

    await store.save()
    const again = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    expect(await (await again.match('/api/libraries/L/songs/S'))!.json()).toEqual({ id: 'S', title: 'Amazing Grace' })

    expect(await again.delete('/api/libraries/L/songs/S')).toBe(true)
    await again.save()
    expect(root.paths()).toEqual(['.redlark/index.json'])
  })

  it('puts song files where they were placed, under their own names', async () => {
    const root = new MemoryFolder()
    const store = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    const url = '/api/libraries/L/attachments/A/content'
    store.place(url, 'Grace Church/Attachments/Amazing Grace/lead sheet.pdf')
    await store.put(url, new Response('%PDF-1.4', { headers: { 'content-type': 'application/pdf' } }))
    expect(await root.text('Grace Church/Attachments/Amazing Grace/lead sheet.pdf')).toBe('%PDF-1.4')
    const back = await store.match(url)
    expect(back!.headers.get('content-type')).toBe('application/pdf')
    expect(await back!.text()).toBe('%PDF-1.4')
  })

  it('writes song and set files, and removes ones the library no longer has', async () => {
    const root = new MemoryFolder()
    // .redlark/index.json notes the library's folder as soon as Redlark starts writing it.
    const libraryFiles = (r: MemoryFolder) => r.paths().filter((p) => !p.startsWith('.redlark/'))
    // A file of the user's own, which Redlark never touches.
    await writeFile(asHandle(root), 'Grace Church/Songs/My own notes', 'mine')
    const store = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    await store.writeTexts('L', 'Grace Church', [
      { file: 'Songs/Amazing Grace', text: '<song>1</song>' },
      { file: 'Songs/Be Thou My Vision', text: '<song>2</song>' },
      { file: 'Sets/2027-01-03', text: '<set/>' },
    ])
    expect(libraryFiles(root)).toEqual([
      'Grace Church/Sets/2027-01-03',
      'Grace Church/Songs/Amazing Grace',
      'Grace Church/Songs/Be Thou My Vision',
      'Grace Church/Songs/My own notes',
    ])

    await store.writeTexts('L', 'Grace Church', [{ file: 'Songs/Amazing Grace', text: '<song>1b</song>' }])
    expect(libraryFiles(root)).toEqual(['Grace Church/Songs/Amazing Grace', 'Grace Church/Songs/My own notes'])
    expect(await root.text('Grace Church/Songs/Amazing Grace')).toBe('<song>1b</song>')

    await store.forgetTexts('L')
    expect(libraryFiles(root)).toEqual(['Grace Church/Songs/My own notes'])
    expect(store.libraryIds()).toEqual([])
  })

  it("starts its own list in a folder with another account's files", async () => {
    const root = new MemoryFolder()
    const first = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    await first.put('/api/libraries/L/sets', json([]))
    await first.save()
    const other = await FolderStore.open(asHandle(root), 'u2', 'https://redlark.test')
    expect(await other.keys()).toEqual([])
  })
})

describe('scan', () => {
  it('finds edited, removed and new song and set files', async () => {
    const root = new MemoryFolder()
    const store = await FolderStore.open(asHandle(root), 'u1', 'https://redlark.test')
    await store.writeTexts('L', 'Grace', [
      { file: 'Songs/Amazing Grace', text: '<song>1</song>', id: 's1' },
      { file: 'Songs/Be Thou My Vision', text: '<song>2</song>', id: 's2' },
      { file: 'Sets/2027-01-03', text: '<set/>', id: 't1' },
    ])
    expect(await store.scan('L')).toEqual({ edited: [], added: [], removed: [] })

    await writeFile(asHandle(root), 'Grace/Songs/Amazing Grace', '<song>1, edited</song>')
    await removeFile(asHandle(root), 'Grace/Songs/Be Thou My Vision')
    await writeFile(asHandle(root), 'Grace/Songs/new.cho', '{title: New}')
    await writeFile(asHandle(root), 'Grace/Sets/.DS_Store', 'junk')
    await writeFile(asHandle(root), 'Grace/Notes.txt', 'not in Songs or Sets')
    const changes = await store.scan('L')
    expect(changes.edited).toEqual([
      {
        path: 'Grace/Songs/Amazing Grace',
        file: 'Songs/Amazing Grace',
        kind: 'song',
        text: '<song>1, edited</song>',
        id: 's1',
        hash: hashText('<song>1</song>'),
      },
    ])
    expect(changes.removed).toEqual([{ path: 'Grace/Songs/Be Thou My Vision', file: 'Songs/Be Thou My Vision', kind: 'song', id: 's2' }])
    expect(changes.added).toEqual([{ path: 'Grace/Songs/new.cho', file: 'Songs/new.cho', kind: 'song', text: '{title: New}' }])

    // Files waiting on the user stay as they are when the library is written again.
    await store.writeTexts(
      'L',
      'Grace',
      [
        { file: 'Songs/Amazing Grace', text: '<song>1</song>', id: 's1' },
        { file: 'Sets/2027-01-03', text: '<set/>', id: 't1' },
      ],
      new Set(['Grace/Songs/Amazing Grace', 'Grace/Songs/Be Thou My Vision']),
    )
    expect(await root.text('Grace/Songs/Amazing Grace')).toBe('<song>1, edited</song>')
    expect((await store.scan('L')).removed.map((r) => r.id)).toEqual(['s2'])

    // Put back: written again on the next write, and not reported in the meantime.
    store.rewrite('L', 'Grace/Songs/Be Thou My Vision')
    store.rewrite('L', 'Grace/Songs/Amazing Grace')
    expect((await store.scan('L')).removed).toEqual([])
    await store.writeTexts('L', 'Grace', [
      { file: 'Songs/Amazing Grace', text: '<song>1</song>', id: 's1' },
      { file: 'Songs/Be Thou My Vision', text: '<song>2</song>', id: 's2' },
      { file: 'Sets/2027-01-03', text: '<set/>', id: 't1' },
    ])
    expect(await root.text('Grace/Songs/Amazing Grace')).toBe('<song>1</song>')
    expect(await root.text('Grace/Songs/Be Thou My Vision')).toBe('<song>2</song>')

    // A new file that couldn't be read isn't reported again until it changes.
    store.skip('Grace/Songs/new.cho', '{title: New}')
    expect((await store.scan('L')).added).toEqual([])
    await writeFile(asHandle(root), 'Grace/Songs/new.cho', '{title: Newer}')
    expect((await store.scan('L')).added.map((a) => a.text)).toEqual(['{title: Newer}'])
  })
})

describe('removeFile', () => {
  it('removes folders left empty, but not the picked folder', async () => {
    const root = new MemoryFolder()
    await writeFile(asHandle(root), 'A/B/c.txt', 'c')
    await writeFile(asHandle(root), 'A/d.txt', 'd')
    await removeFile(asHandle(root), 'A/B/c.txt')
    expect(root.paths()).toEqual(['A/d.txt'])
    await removeFile(asHandle(root), 'A/d.txt')
    expect(root.folders.size).toBe(0)
    await removeFile(asHandle(root), 'A/d.txt') // already gone
  })
})

it('hashes text steadily', () => {
  expect(hashText('Amazing Grace')).toBe(hashText('Amazing Grace'))
  expect(hashText('Amazing Grace')).not.toBe(hashText('Amazing grace'))
  expect(hashText('')).toMatch(/^[0-9a-f]{8}$/)
})

describe('saving into the same folder again', () => {
  const ORIGIN = 'https://redlark.test'
  const layout: LibraryLayout & { songs: { id: string; file: string; text: string }[] } = {
    songs: Array.from({ length: 6 }, (_, i) => ({ id: `s${i}`, file: `Songs/Song ${i}`, text: `<song>${i}</song>` })),
    sets: [{ file: 'Sets/2027-01-03', text: '<set/>' }],
    attachments: [{ file: 'Attachments/Song 0/lead sheet.pdf' }],
  }
  const files = [...layout.songs, ...layout.sets]
  const libs = [{ id: 'arch', name: 'Archive' }]
  const top = (root: MemoryFolder) => [...root.folders.keys()].sort()

  /** One save as the app does it: open the folder, name the libraries, write the files, note them. */
  async function save(root: MemoryFolder, stopAfter = Infinity) {
    const store = await FolderStore.open(asHandle(root), 'u1', ORIGIN)
    let done = 0
    store.shouldStop = () => done >= stopAfter
    store.onProgress = (n) => (done = n)
    const names = await store.folderNames(libs, (_id, name) => store.onlyHolds(name, layout))
    await store.scan('arch')
    await store.writeTexts('arch', names.arch, files)
    await store.save()
    return names.arch
  }

  it('keeps one folder per library however many times it saves', async () => {
    const root = new MemoryFolder()
    for (let i = 0; i < 4; i++) expect(await save(root)).toBe('Archive')
    expect(top(root)).toEqual(['.redlark', 'Archive'])
    // Nothing changed, so nothing is written but the index.
    const before = writes
    await save(root)
    expect(writes - before).toBeLessThanOrEqual(1)
  })

  it('carries on in the same folder after a save that was cut short', async () => {
    const root = new MemoryFolder()
    await expect(save(root, 3)).rejects.toBeInstanceOf(FolderSaveStopped)
    expect(root.paths().filter((p) => p.startsWith('Archive/'))).toHaveLength(3)
    // The folder was noted before the first file went in, so the next save goes back into it and
    // doesn't write the three files again.
    const before = writes
    expect(await save(root)).toBe('Archive')
    expect(writes - before).toBe(files.length - 3 + 1) // the rest, and the index
    expect(top(root)).toEqual(['.redlark', 'Archive'])
    expect(root.paths().filter((p) => p.startsWith('Archive/'))).toHaveLength(files.length)
  })

  it("goes back into a folder left by a save whose index was never written", async () => {
    const root = new MemoryFolder()
    // What an older version left when the app was closed in the middle of its first save.
    for (const f of files.slice(0, 4)) await writeFile(asHandle(root), `Archive/${f.file}`, f.text)
    await writeFile(asHandle(root), 'Archive/Songs/Song 4.crswap', '<so') // a write cut short
    await writeFile(asHandle(root), 'Archive/Attachments/Song 0/lead sheet.pdf', '%PDF')
    await writeFile(asHandle(root), 'Archive (2)/Songs/Song 0', '<song>0</song>')
    const store = await FolderStore.open(asHandle(root), 'u1', ORIGIN)
    expect(await store.onlyHolds('Archive', layout)).toBe(true)
    expect(await save(root)).toBe('Archive')
    expect(await save(root)).toBe('Archive')
    expect(top(root)).toEqual(['.redlark', 'Archive', 'Archive (2)'])
    // Files already there count as Redlark's, so they aren't reported as new songs.
    const again = await FolderStore.open(asHandle(root), 'u1', ORIGIN)
    expect((await again.scan('arch')).added).toEqual([])
  })

  it("still keeps out of a folder with files that aren't Redlark's", async () => {
    const edited = new MemoryFolder()
    await writeFile(asHandle(edited), 'Archive/Songs/Song 0', '<song>my own version</song>')
    expect(await save(edited)).toBe('Archive (2)')
    expect(await edited.text('Archive/Songs/Song 0')).toBe('<song>my own version</song>')

    const extra = new MemoryFolder()
    await writeFile(asHandle(extra), 'Archive/Songs/Song 0', '<song>0</song>')
    await writeFile(asHandle(extra), 'Archive/Notes.txt', 'mine')
    expect(await save(extra)).toBe('Archive (2)')

    const unknownSong = new MemoryFolder()
    await writeFile(asHandle(unknownSong), 'Archive/Songs/Not in Redlark', '<song/>')
    expect(await save(unknownSong)).toBe('Archive (2)')
  })

  it('writes a library again when its whole folder was deleted, without asking about every song', async () => {
    const root = new MemoryFolder()
    await save(root)
    await removeFile(asHandle(root), 'Archive/Sets/2027-01-03')
    for (const f of layout.songs) await removeFile(asHandle(root), `Archive/${f.file}`)
    expect(top(root)).toEqual(['.redlark'])
    const store = await FolderStore.open(asHandle(root), 'u1', ORIGIN)
    expect(await store.scan('arch')).toEqual({ edited: [], added: [], removed: [] })
    expect(await save(root)).toBe('Archive')
    expect(root.paths().filter((p) => p.startsWith('Archive/'))).toHaveLength(files.length)
  })
})
