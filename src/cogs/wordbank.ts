import * as path from "path"
import * as fs from "fs"

const ROOT = path.resolve(__dirname, "..", "..")
const WORDS_PATH = path.join(ROOT, "data", "words.txt")

const COMMON_SUFFIXES = [
  "ing","tion","sion","ness","ment","ful","less","er","est","ly","ity","ive",
  "ous","able","ible","age","ance","ence","ist","ism","ship","hood","dom",
  "al","ic","ical","y","ty","cy","ry","fy","ize","ise","ate","en","ify",
  "ant","ent","ary","ory","or","ar","ure","age","ette","ess","let",
]
const COMMON_CONTAINS = [
  "ea","ie","ou","qu","ch","sh","th","ph","gh","ck","ll","ee","oo","ss",
  "tt","mm","nn","rr","pp","zz","ff","gg","bb","dd","cc","tion","ough",
  "augh","eigh","ight","atch","etch","itch","otch","utch","ance","ence",
  "str","spr","scr","spl","thr","chr","phr","sch","tch","dge","ture","sure",
  "x","z","q","j","v","w","k","y",
]
const COMMON_PREFIXES_2 = [
  "ab","ac","ad","ag","al","an","ap","ar","as","at","ba","be","bi","bo",
  "br","ca","ce","ch","ci","cl","co","cr","da","de","di","do","dr","ea",
  "em","en","ex","fa","fe","fi","fl","fo","fr","ga","ge","gl","go","gr",
  "ha","he","hi","ho","hu","im","in","ir","jo","ka","la","le","li","lo",
  "ma","me","mi","mo","na","ne","no","nu","pa","pe","ph","pi","pl","po",
  "pr","ra","re","ri","ro","sa","sc","se","sh","si","so","sp","st","su",
  "ta","te","ti","to","tr","un","va","ve","vi","wa","we","wi","wo","wr",
]

let _wordsCache: Set<string> | null = null
let _indexCache: any | null = null

export function loadWords(): Set<string> {
  if (_wordsCache !== null) return _wordsCache
  try {
    const text = fs.readFileSync(WORDS_PATH, { encoding: "utf-8" })
    const words = new Set(text.split("\n").map((ln) => ln.trim().toLowerCase()).filter((ln) => ln.trim()))
    const filtered = new Set([...words].filter((w) => /^[a-z]+$/.test(w) && w.length >= 2 && w.length <= 20))
    _wordsCache = filtered
    return _wordsCache
  } catch {
    _wordsCache = new Set()
    return _wordsCache
  }
}

export function buildIndex(words: Set<string> | null = null): any {
  if (_indexCache !== null && words === null) return _indexCache
  if (words === null) words = loadWords()
  const idx: any = {
    by_start: {},
    by_end: {},
    by_contains: {},
    by_length: {},
    by_startend: {},
    by_startlen: {},
    by_has_double: {},
    by_vowel_count: {},
    by_starts_vowel: { vowel: new Set(), consonant: new Set() },
    all: new Set(words),
  }
  const vowels = new Set("aeiou")
  for (const w of words) {
    for (const n of [1, 2]) {
      const k = w.slice(0, n)
      if (!idx.by_start[k]) idx.by_start[k] = new Set()
      idx.by_start[k].add(w)
    }
    for (const n of [2, 3, 4]) {
      if (w.length >= n) {
        const k = w.slice(-n)
        if (!idx.by_end[k]) idx.by_end[k] = new Set()
        idx.by_end[k].add(w)
      }
    }
    for (const n of [2, 3]) {
      for (let i = 0; i <= w.length - n; i++) {
        const k = w.slice(i, i + n)
        if (!idx.by_contains[k]) idx.by_contains[k] = new Set()
        idx.by_contains[k].add(w)
      }
    }
    for (const sub of COMMON_CONTAINS) {
      if (w.includes(sub)) {
        if (!idx.by_contains[sub]) idx.by_contains[sub] = new Set()
        idx.by_contains[sub].add(w)
      }
    }
    if (!idx.by_length[w.length]) idx.by_length[w.length] = new Set()
    idx.by_length[w.length].add(w)
    const sk = `${w[0]}|${w[w.length - 1]}`
    if (!idx.by_startend[sk]) idx.by_startend[sk] = new Set()
    idx.by_startend[sk].add(w)
    const sl = `${w[0]}|${w.length}`
    if (!idx.by_startlen[sl]) idx.by_startlen[sl] = new Set()
    idx.by_startlen[sl].add(w)
    for (const ch of new Set(w)) {
      if (w.includes(ch + ch)) {
        if (!idx.by_has_double[ch + ch]) idx.by_has_double[ch + ch] = new Set()
        idx.by_has_double[ch + ch].add(w)
      }
    }
    const vc = [...w].filter((c) => vowels.has(c)).length
    if (!idx.by_vowel_count[vc]) idx.by_vowel_count[vc] = new Set()
    idx.by_vowel_count[vc].add(w)
    if (vowels.has(w[0])) idx.by_starts_vowel.vowel.add(w)
    else idx.by_starts_vowel.consonant.add(w)
  }
  if (words === null || _indexCache === null) _indexCache = idx
  return idx
}

export function answersFor(kind: string, payload: string, words: Set<string> | null = null): string[] {
  const idx = buildIndex(words)
  const p = String(payload).trim().toLowerCase()
  const out: Set<string> = new Set()
  if (kind === "startswith") {
    for (const w of (idx.by_start[p] ?? [])) out.add(w)
  } else if (kind === "endswith") {
    for (const w of (idx.by_end[p] ?? [])) out.add(w)
  } else if (kind === "contains") {
    for (const w of (idx.by_contains[p] ?? [])) out.add(w)
  } else if (kind === "length") {
    const n = Number(p)
    if (!Number.isNaN(n)) for (const w of (idx.by_length[n] ?? [])) out.add(w)
  } else if (kind === "startend") {
    for (const w of (idx.by_startend[p] ?? [])) out.add(w)
  } else if (kind === "startlen") {
    for (const w of (idx.by_startlen[p] ?? [])) out.add(w)
  } else if (kind === "has_double") {
    for (const w of (idx.by_has_double[p] ?? [])) out.add(w)
  } else if (kind === "vowel_count") {
    const n = Number(p)
    if (!Number.isNaN(n)) for (const w of (idx.by_vowel_count[n] ?? [])) out.add(w)
  } else if (kind === "starts_vowel") {
    for (const w of (idx.by_starts_vowel[p as "vowel" | "consonant"] ?? [])) out.add(w)
  } else if (kind === "ends_vowel") {
    const vowelSet = new Set("aeiou")
    for (const w of idx.all) {
      if (p === "vowel" ? vowelSet.has(w[w.length - 1]) : !vowelSet.has(w[w.length - 1])) out.add(w)
    }
  }
  return [...out].sort()
}

export function validateWord(word: string, kind: string, payload: string, words: Set<string> | null = null): boolean {
  const w = String(word || "").toLowerCase().replace(/[^a-z]/g, "")
  if (!w || String(word).includes(" ")) return false
  if (words === null) words = loadWords()
  if (!words.has(w)) return false
  if (kind === "startswith") return w.startsWith(payload.toLowerCase())
  if (kind === "endswith") return w.endsWith(payload.toLowerCase())
  if (kind === "contains") return w.includes(payload.toLowerCase())
  if (kind === "length") {
    const n = Number(payload)
    return !Number.isNaN(n) && w.length === n
  }
  if (kind === "startend") {
    const parts = payload.toLowerCase().split("|")
    if (parts.length !== 2) return false
    return w.startsWith(parts[0]) && w.endsWith(parts[1])
  }
  if (kind === "startlen") {
    const parts = payload.toLowerCase().split("|")
    if (parts.length !== 2) return false
    return w.startsWith(parts[0]) && w.length === Number(parts[1])
  }
  if (kind === "has_double") return w.includes(payload.toLowerCase())
  if (kind === "vowel_count") {
    const n = Number(payload)
    if (Number.isNaN(n)) return false
    return [...w].filter((c) => "aeiou".includes(c)).length === n
  }
  if (kind === "starts_vowel") return payload === "vowel" ? "aeiou".includes(w[0]) : !"aeiou".includes(w[0])
  if (kind === "ends_vowel") return payload === "vowel" ? "aeiou".includes(w[w.length - 1]) : !"aeiou".includes(w[w.length - 1])
  return false
}

export function countAnswers(kind: string, payload: string): number {
  return answersFor(kind, payload).length
}

export function buildWordRules(minAnswers: number = 15): Array<[string, string, string]> {
  const words = loadWords()
  const idx = buildIndex(words)
  const rules: Array<[string, string, string]> = []
  const _add = (prompt: string, kind: string, payload: string) => {
    if (answersFor(kind, payload, words).length >= minAnswers) {
      rules.push([prompt, kind, payload])
    }
  }
  for (const ch of "abcdefghijklmnopqrstuvwxyz") {
    _add(`Type a word that starts with ${ch.toUpperCase()}`, "startswith", ch)
  }
  for (const pref of COMMON_PREFIXES_2) {
    _add(`Type a word that starts with ${pref.toUpperCase()}`, "startswith", pref)
  }
  for (const pref of ["str","pre","pro","con","dis","over","under","out","re","de","ex","in","un","thr","spr","scr","spl","chr","sch","tri","multi","super","micro","auto","tele","bio","geo","photo","psycho"]) {
    _add(`Type a word that starts with ${pref.toUpperCase()}`, "startswith", pref)
  }
  for (const suf of COMMON_SUFFIXES) {
    _add(`Type a word that ends with ${suf.toUpperCase()}`, "endswith", suf)
  }
  for (const sub of COMMON_CONTAINS) {
    if (sub.length === 1) {
      _add(`Type a word that contains the letter ${sub.toUpperCase()}`, "contains", sub)
    } else if (["ll","ee","oo","ss","tt","mm","nn","rr","pp"].includes(sub)) {
      _add(`Type a word that contains DOUBLE ${sub.toUpperCase()} (${sub})`, "contains", sub)
    } else {
      _add(`Type a word that contains ${sub.toUpperCase()}`, "contains", sub)
    }
  }
  for (let ln = 3; ln <= 12; ln++) {
    _add(`Type a word that is exactly ${ln} letters long`, "length", String(ln))
  }
  for (const [s, e] of [["a","e"],["s","t"],["m","y"],["c","e"],["b","e"],["t","e"],["p","e"],["h","e"],["l","e"],["r","e"],["s","s"],["c","t"],["p","t"],["a","n"],["e","e"],["d","y"],["f","y"],["g","y"],["n","e"],["w","e"]]) {
    _add(`Type a word that starts with ${s.toUpperCase()} and ends with ${e.toUpperCase()}`, "startend", `${s}|${e}`)
  }
  for (const s of "abcdefghilmnoprstw") {
    for (const ln of [4,5,6,7]) {
      _add(`Type a word that starts with ${s.toUpperCase()} and is ${ln} letters long`, "startlen", `${s}|${ln}`)
    }
  }
  for (const dbl of ["ll","ee","oo","ss","tt","mm","nn","rr","pp","ff","gg","zz"]) {
    _add(`Type a word with double ${dbl.toUpperCase()[0]} (${dbl})`, "has_double", dbl)
  }
  for (const vc of [1,2,3,4,5]) {
    _add(`Type a word with exactly ${vc} vowel${vc !== 1 ? "s" : ""}`, "vowel_count", String(vc))
  }
  _add("Type a word that starts with a vowel", "starts_vowel", "vowel")
  _add("Type a word that starts with a consonant", "starts_vowel", "consonant")
  _add("Type a word that ends with a vowel", "ends_vowel", "vowel")
  _add("Type a word that ends with a consonant", "ends_vowel", "consonant")
  return rules
}

export const WORD_RULES: Array<[string, string, string]> = buildWordRules(15)

export function wordBankStats(): any {
  const words = loadWords()
  return {
    totalWords: words.size,
    totalRules: WORD_RULES.length,
    rulesByKind: Object.fromEntries(
      [...new Set(WORD_RULES.map((r) => r[1]))].map((k) => [k, WORD_RULES.filter((r) => r[1] === k).length])
    ),
    minAnswersPerRule: Math.min(...WORD_RULES.map((r) => answersFor(r[1], r[2]).length), 0),
    maxAnswersPerRule: Math.max(...WORD_RULES.map((r) => answersFor(r[1], r[2]).length), 0),
  }
}

export function randomRuleWithAnswers(): [string, string, string] {
  return WORD_RULES[Math.floor(Math.random() * WORD_RULES.length)] ?? ["Type a word that starts with A", "startswith", "a"]
}
