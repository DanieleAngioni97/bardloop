/** Il colore medio di una copertina, scurito quanto basta perché il testo bianco si legga. */
export function coloreMedio(pixel: Uint8ClampedArray): string {
  let r = 0
  let g = 0
  let b = 0
  let n = 0
  for (let i = 0; i < pixel.length; i += 4) {
    r += pixel[i]
    g += pixel[i + 1]
    b += pixel[i + 2]
    n += 1
  }
  if (n === 0) return 'rgb(35, 38, 58)'
  const luce = (0.299 * r + 0.587 * g + 0.114 * b) / n
  const scala = luce > 110 ? 110 / luce : 1
  const c = (v: number) => Math.round((v / n) * scala)
  return `rgb(${c(r)}, ${c(g)}, ${c(b)})`
}
