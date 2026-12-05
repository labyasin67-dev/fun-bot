import { Canvas, createCanvas, loadImage, registerFont, CanvasImage, CanvasRenderingContext2D, TextMetrics } from "canvas"

const WIDTH = 1200
const HEIGHT = 630
const FONTS = __dirname + "/../../assets/fonts"
const FONT_SANS = FONTS + "/DejaVuSans.ttf"
const FONT_BOLD = FONTS + "/DejaVuSans-Bold.ttf"

const WHITE = [255, 255, 255]
const NAME_COLOR = [230, 230, 230]
const HANDLE_COLOR = [150, 150, 150]
const MARK_COLOR = [90, 90, 90]

registerFont(FONT_SANS, { family: "DejaVuSans" })
registerFont(FONT_BOLD, { family: "DejaVuSans-Bold" })

function _coverSquare(im: CanvasImage, size: number): CanvasImage {
  const canvas = createCanvas(size, size)
  const ctx = canvas.getContext("2d")
  const w = im.width
  const h = im.height
  if (w === 0 || h === 0) {
    ctx.fillStyle = "#141414"
    ctx.fillRect(0, 0, size, size)
    return canvas
  }
  const scale = Math.max(size / w, size / h)
  const nw = Math.max(1, Math.floor(w * scale))
  const nh = Math.max(1, Math.floor(h * scale))
  ctx.drawImage(im, 0, 0, nw, nh)
  const left = Math.floor((nw - size) / 2)
  const top = Math.floor((nh - size) / 2)
  const tmp = createCanvas(size, size)
  const tctx = tmp.getContext("2d")
  tctx.drawImage(canvas, -left, -top)
  const imgData = tctx.getImageData(0, 0, size, size)
  for (let i = 0; i < imgData.data.length; i += 4) {
    const g = (imgData.data[i] + imgData.data[i + 1] + imgData.data[i + 2]) / 3
    imgData.data[i] = g
    imgData.data[i + 1] = g
    imgData.data[i + 2] = g
  }
  tctx.putImageData(imgData, 0, 0)
  return tmp
}

function _chunks(draw: CanvasRenderingContext2D, word: string, font: string, maxWidth: number): string[] {
  if (draw.measureText(word).width <= maxWidth) return [word]
  const parts: string[] = []
  let buf = ""
  for (const ch of word) {
    const trial = buf + ch
    if (buf && draw.measureText(trial).width > maxWidth) {
      parts.push(buf)
      buf = ch
    } else {
      buf = trial
    }
  }
  if (buf) parts.push(buf)
  return parts
}

function _wrap(draw: CanvasRenderingContext2D, text: string, font: string, maxWidth: number): string[] {
  const lines: string[] = []
  const paras = (text || "").split("\n") || [""]
  for (const para of paras) {
    const words: string[] = []
    for (const word of para.split(/\s+/)) {
      words.push(..._chunks(draw, word, font, maxWidth))
    }
    if (!words.length) {
      lines.push("")
      continue
    }
    let cur = words[0]
    for (let i = 1; i < words.length; i++) {
      const trial = cur + " " + words[i]
      if (draw.measureText(trial).width <= maxWidth) {
        cur = trial
      } else {
        lines.push(cur)
        cur = words[i]
      }
    }
    lines.push(cur)
  }
  return lines
}

function _lineH(ctx: CanvasRenderingContext2D): number {
  const metrics = ctx.measureText("M")
  return metrics.actualBoundingBoxAscent + metrics.actualBoundingBoxDescent
}

function _blockH(lines: string[], font: CanvasRenderingContext2D, spacing: number): number {
  if (!lines.length) return 0
  const lh = _lineH(font)
  return lh * lines.length + spacing * Math.max(0, lines.length - 1)
}

export async function renderQuote(opts: {
  text: string
  displayName: string
  username?: string | null
  avatarBytes?: Buffer | null
}): Promise<Buffer | null> {
  const canvas = createCanvas(WIDTH, HEIGHT)
  const ctx = canvas.getContext("2d")
  ctx.fillStyle = "#000000"
  ctx.fillRect(0, 0, WIDTH, HEIGHT)

  if (opts.avatarBytes) {
    try {
      const img = await loadImage(opts.avatarBytes)
      const av = _coverSquare(img, HEIGHT)
      ctx.drawImage(av, 0, 0, HEIGHT, HEIGHT, 0, 0, HEIGHT, HEIGHT)
      const fade = createCanvas(WIDTH, 1)
      const fctx = fade.getContext("2d")
      const fdata = fctx.getImageData(0, 0, WIDTH, 1)
      const start = 300
      const end = 720
      for (let x = 0; x < WIDTH; x++) {
        let v = 0
        if (x > start && x < end) v = Math.floor(255 * ((x - start) / (end - start)))
        else if (x >= end) v = 255
        fdata.data[x * 4] = v
        fdata.data[x * 4 + 1] = v
        fdata.data[x * 4 + 2] = v
        fdata.data[x * 4 + 3] = 255
      }
      fctx.putImageData(fdata, 0, 0)
      ctx.drawImage(fade, 0, 0, WIDTH, HEIGHT, 0, 0, WIDTH, HEIGHT)
    } catch {
      ctx.fillStyle = "#000000"
      ctx.fillRect(0, 0, WIDTH, HEIGHT)
    }
  }

  ctx.textBaseline = "alphabetic"
  const textLeft = 680
  const textRight = 1150
  const maxW = textRight - textLeft
  const body = (opts.text || "").trim() || " "
  let fontSize = 54
  let spacing = 8
  let qfont = "bold " + fontSize + "px \"DejaVuSans-Bold\""
  let lines: string[] = []
  while (fontSize >= 18) {
    qfont = "bold " + fontSize + "px \"DejaVuSans-Bold\""
    spacing = Math.max(6, Math.floor(fontSize / 8))
    ctx.font = qfont
    lines = _wrap(ctx, body, qfont, maxW)
    let overflow = false
    for (const ln of lines) {
      if (ln && ctx.measureText(ln).width > maxW) { overflow = true; break }
    }
    if (_blockH(lines, ctx, spacing) <= 390 && !overflow && lines.length <= 10) break
    fontSize -= 2
  }
  if (fontSize < 18) {
    qfont = "bold 18px \"DejaVuSans-Bold\""
    spacing = 6
    ctx.font = qfont
    lines = _wrap(ctx, body, qfont, maxW)
    if (lines.length > 10) {
      lines.length = 10
      lines[9] = (lines[9].trimEnd() + "\u2026").slice(0, Math.max(1, lines[9].length))
    }
  }

  const nameFont = "22px \"DejaVuSans\""
  const handleFont = "16px \"DejaVuSans\""
  const markFont = "14px \"DejaVuSans\""
  const nameLine = "- " + (opts.displayName || "Unknown").trim()
  const handle = (opts.username || "").trim().replace(/^@/, "")
  const handleLine = handle ? "@" + handle : ""

  ctx.font = qfont
  const quoteH = _blockH(lines, ctx, spacing)
  ctx.font = nameFont
  const nameH = _lineH(ctx)
  ctx.font = handleFont
  const handleH = handleLine ? _lineH(ctx) : 0
  const gap = 28
  const blockH = quoteH + gap + nameH + (handleLine ? 8 + handleH : 0)
  let y = Math.max(40, Math.floor((HEIGHT - blockH) / 2))
  const lh = _lineH(ctx)
  ctx.font = qfont
  ctx.fillStyle = "rgb(" + WHITE[0] + "," + WHITE[1] + "," + WHITE[2] + ")"
  for (const ln of lines) {
    const w = ctx.measureText(ln).width
    ctx.fillText(ln, textLeft + (maxW - w) / 2, y)
    y += lh + spacing
  }
  y += gap - spacing

  ctx.font = nameFont
  ctx.fillStyle = "rgb(" + NAME_COLOR[0] + "," + NAME_COLOR[1] + "," + NAME_COLOR[2] + ")"
  const nw = ctx.measureText(nameLine).width
  ctx.fillText(nameLine, textLeft + (maxW - nw) / 2, y)
  y += nameH + 8

  if (handleLine) {
    ctx.font = handleFont
    ctx.fillStyle = "rgb(" + HANDLE_COLOR[0] + "," + HANDLE_COLOR[1] + "," + HANDLE_COLOR[2] + ")"
    const hw = ctx.measureText(handleLine).width
    ctx.fillText(handleLine, textLeft + (maxW - hw) / 2, y)
  }

  const mark = "Meowchi"
  ctx.font = markFont
  ctx.fillStyle = "rgb(" + MARK_COLOR[0] + "," + MARK_COLOR[1] + "," + MARK_COLOR[2] + ")"
  const mw = ctx.measureText(mark).width
  ctx.fillText(mark, WIDTH - 24 - mw, HEIGHT - 28)

  return canvas.toBuffer("image/png")
}

export async function renderQuoteImage(opts: {
  text: string
  displayName: string
  username?: string | null
  avatarBytes?: Buffer | null
}): Promise<Buffer | null> {
  return renderQuote(opts)
}
