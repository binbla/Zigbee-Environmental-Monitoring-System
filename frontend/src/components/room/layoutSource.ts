import {
  applyEdits, createScanner, findNodeAtLocation, modify, parse, parseTree, printParseErrorCode,
  type ParseError, type JSONPath,
} from 'jsonc-parser'
import type { Layout, SavedRoom } from './model'

export function parseLayoutSource(source: string): unknown {
  const errors: ParseError[] = []
  const result: unknown = parse(source, errors, {allowTrailingComma: true})
  if (errors.length) {
    const {offset, error} = errors[0]
    const lines = source.slice(0, offset).split(/\r\n?|\n/)
    throw new Error(`JSONC 第 ${lines.length} 行，第 ${lines[lines.length - 1].length + 1} 列：${printParseErrorCode(error)}`)
  }
  return result
}

// Removing the last array element via modify() can truncate a trailing comment.
// Keep surrounding trivia and remove only the object and its optional following comma.
function removeRow(text: string, path: JSONPath): string {
  const root = parseTree(text, [], {allowTrailingComma: true})
  const row = root && findNodeAtLocation(root, path)
  if (!row) throw new Error('无法定位布局中的物件或布点')
  const scanner = createScanner(text, true)
  scanner.setPosition(row.offset + row.length)
  const edits = [{offset: row.offset, length: row.length, content: ''}]
  scanner.scan()
  if (text[scanner.getTokenOffset()] === ',') {
    edits.push({offset: scanner.getTokenOffset(), length: 1, content: ''})
  }
  return applyEdits(text, edits)
}

// The visual editor changes fields, deletes rows or appends new ones. Patch just those
// paths so comments, omitted defaults and formatting on untouched rows survive.
export function layoutSource(record: SavedRoom, layout: Layout): string {
  if (!record.source) return JSON.stringify(layout, null, 2)
  let text = record.source
  function patch(path: JSONPath, value: unknown) {
    text = applyEdits(text, modify(text, path, value, {}))
  }
  function fields<T extends object>(path: JSONPath, before: T, after: T) {
    for (const key of Object.keys(after) as (keyof T & string)[]) {
      if (before[key] !== after[key]) patch([...path, key], after[key])
    }
  }
  fields(['room'], record.layout.room, layout.room)
  for (const key of ['objects', 'probes'] as const) {
    const before = record.layout[key]
    const after = layout[key]
    const remaining = new Set(after.map(item => item.id))
    for (let i = before.length - 1; i >= 0; i--) {
      if (!remaining.has(before[i].id)) text = removeRow(text, [key, i])
    }
    after.forEach((item, index) => {
      const original = before.find(row => row.id === item.id)
      if (original) fields([key, index], original, item)
      else patch([key, -1], item)
    })
  }
  return text
}
