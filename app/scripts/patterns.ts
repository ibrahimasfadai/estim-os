/**
 * Lists every pattern in app/src for tests/test_patterns.py, as JSON [file, line, text] on stdout. A pattern is a
 * regex literal, a RegExp call, or a list of two or more string literals whose items are passed to a string search
 * (includes, startsWith, indexOf ...) inside an iteration over the list. Test files are skipped.
 *
 * Run: bun app/scripts/patterns.ts [repo root]
 */
import { readFileSync, readdirSync } from 'node:fs'
import { join, relative } from 'node:path'
import { parseSync } from 'vite'

type Node = { type: string; start: number; end: number; [key: string]: any }

const ITERATE = new Set(['some', 'every', 'find', 'findIndex', 'findLast', 'findLastIndex', 'filter', 'map', 'flatMap', 'forEach', 'reduce'])
const SEARCH = new Set(['includes', 'startsWith', 'endsWith', 'indexOf', 'lastIndexOf', 'search', 'match', 'matchAll', 'replace', 'replaceAll', 'split'])

function* walk(n: unknown): Generator<Node> {
  if (Array.isArray(n)) for (const c of n) yield* walk(c)
  else if (n && typeof n === 'object' && 'type' in n) {
    yield n as Node
    for (const v of Object.values(n)) yield* walk(v)
  }
}

const unwrap = (n: Node): Node => (['TSAsExpression', 'TSSatisfiesExpression', 'ParenthesizedExpression'].includes(n.type) ? unwrap(n.expression) : n)
const isString = (n: Node | null) => !!n && ((n.type === 'Literal' && typeof n.value === 'string') || (n.type === 'TemplateLiteral' && n.expressions.length === 0))
const isRegExp = (n: Node) => n.callee.type === 'Identifier' && n.callee.name === 'RegExp'

function patterns(root: string, path: string): [string, number, string][] {
  const src = readFileSync(path, 'utf8')
  const file = relative(root, path).split('\\').join('/')
  const at = (n: Node, text: Node): [string, number, string] => [file, src.slice(0, n.start).split('\n').length, src.slice(text.start, text.end).replace(/[ \t\r\n]+/g, ' ')]
  const parsed = parseSync(path, src)
  if (parsed.errors.length) throw new Error(`${file}: ${parsed.errors[0].message}`)
  const program = parsed.program as unknown as Node

  const wordList = (n: Node): Node | null => {
    n = unwrap(n)
    if (n.type === 'NewExpression' && n.callee.type === 'Identifier' && n.callee.name === 'Set' && n.arguments.length) n = unwrap(n.arguments[0])
    return n.type === 'ArrayExpression' && n.elements.length >= 2 && n.elements.every(isString) ? n : null
  }
  const named = new Map<string, Node>()
  for (const n of walk(program)) {
    const list = n.type === 'VariableDeclarator' && n.id.type === 'Identifier' && n.init ? wordList(n.init) : null
    if (list) named.set(n.id.name, list)
  }
  const listOf = (n: Node) => { const u = unwrap(n); return u.type === 'Identifier' ? named.get(u.name) ?? null : wordList(u) }
  const isSearch = (c: Node) => (c.type === 'CallExpression' && c.callee.type === 'MemberExpression' && !c.callee.computed && SEARCH.has(c.callee.property.name))
    || ((c.type === 'CallExpression' || c.type === 'NewExpression') && isRegExp(c))
  const searches = (body: Node, item: string) => [...walk(body)].some((c) => isSearch(c) && [...walk(c.arguments)].some((a) => a.type === 'Identifier' && a.name === item))

  const out: [string, number, string][] = []
  for (const n of walk(program)) {
    if (n.type === 'Literal' && n.regex) out.push(at(n, n))
    else if ((n.type === 'CallExpression' || n.type === 'NewExpression') && isRegExp(n)) out.push(at(n, n.arguments[0] ?? n))
    else if (n.type === 'CallExpression' && n.callee.type === 'MemberExpression' && !n.callee.computed && ITERATE.has(n.callee.property.name)) {
      const list = listOf(n.callee.object)
      const fn = n.arguments[0]
      if (list && fn && ['ArrowFunctionExpression', 'FunctionExpression'].includes(fn.type) && fn.params[0]?.type === 'Identifier' && searches(fn.body, fn.params[0].name)) out.push(at(n, list))
    } else if (n.type === 'ForOfStatement' && n.left.type === 'VariableDeclaration' && n.left.declarations[0].id.type === 'Identifier') {
      const list = listOf(n.right)
      if (list && searches(n.body, n.left.declarations[0].id.name)) out.push(at(n, list))
    }
  }
  return out
}

const root = process.argv[2] ?? join(import.meta.dirname, '..', '..')
const src = join(root, 'app', 'src')
const files = (readdirSync(src, { recursive: true }) as string[])
  .filter((f) => (f.endsWith('.ts') || f.endsWith('.tsx')) && !f.endsWith('.test.ts') && !f.endsWith('.test.tsx'))
  .sort()
console.log(JSON.stringify(files.flatMap((f) => patterns(root, join(src, f)))))
