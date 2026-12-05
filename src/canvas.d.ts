declare module "canvas" {
  export class Canvas {
    width: number
    height: number
    getContext(contextId: "2d"): CanvasRenderingContext2D
    toBuffer(mimeType?: string): Buffer
  }
  export function createCanvas(width: number, height: number): Canvas
  export function loadImage(image: Buffer | string): Promise<CanvasImage>
  export function registerFont(path: string, opts: { family: string }): void
  export class CanvasImage {
    width: number
    height: number
  }
  export interface CanvasRenderingContext2D {
    fillStyle: string | CanvasGradient | CanvasPattern
    font: string
    textBaseline: string
    globalAlpha: number
    fillRect(x: number, y: number, w: number, h: number): void
    drawImage(image: CanvasImage, dx: number, dy: number): void
    drawImage(image: CanvasImage, dx: number, dy: number, dW: number, dH: number): void
    drawImage(image: CanvasImage, sx: number, sy: number, sW: number, sH: number, dx: number, dy: number, dW: number, dH: number): void
    measureText(text: string): TextMetrics
    fillText(text: string, x: number, y: number): void
    getImageData(sx: number, sy: number, sw: number, sh: number): ImageData
    putImageData(imagedata: ImageData, dx: number, dy: number): void
  }
  export interface TextMetrics {
    width: number
    actualBoundingBoxAscent: number
    actualBoundingBoxDescent: number
  }
  export interface ImageData {
    data: Uint8ClampedArray
    width: number
    height: number
  }
  export interface CanvasGradient {
    addColorStop(offset: number, color: string): void
  }
  export interface CanvasPattern {}
}
