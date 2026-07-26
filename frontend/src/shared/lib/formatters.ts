/**
 * Formats a duration in seconds into `MM:SS.mmm` or `SS.mmm`
 */
export function formatLapTime(seconds: number | null | undefined): string {
  if (seconds == null || isNaN(seconds) || seconds <= 0) return '--:--.---'
  const m = Math.floor(seconds / 60)
  const s = (seconds % 60).toFixed(3)
  const sPadded = parseFloat(s) < 10 ? '0' + s : s
  return m > 0 ? `${m.toString().padStart(2, '0')}:${sPadded}` : sPadded
}

/**
 * Formats a delta in seconds with sign e.g. `+0.142s` or `-0.085s`
 */
export function formatDelta(seconds: number | null | undefined): string {
  if (seconds == null || isNaN(seconds)) return '0.000s'
  const sign = seconds > 0 ? '+' : ''
  return `${sign}${seconds.toFixed(3)}s`
}

/**
 * Formats date/time string e.g. `2026-07-26 14:30`
 */
export function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return ''
  try {
    const d = new Date(dateStr)
    return d.toLocaleString('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return dateStr
  }
}
