import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { themeTokens } from '@/theme/tokens'

const srcDir = join(process.cwd(), 'src')

function collectSourceFiles(dir: string): string[] {
  const files: string[] = []
  for (const entry of readdirSync(dir)) {
    if (entry === '__tests__' || entry === 'test') {
      continue
    }
    const full = join(dir, entry)
    const stats = statSync(full)
    if (stats.isDirectory()) {
      files.push(...collectSourceFiles(full))
    } else if (/\.(ts|tsx|css)$/.test(entry)) {
      files.push(full)
    }
  }
  return files
}

const FORBIDDEN_BACKGROUNDS =
  /\bbg-white\b|\bbg-(?:slate|gray|zinc|neutral|stone)-\d+\b|\bbg-(?:blue|emerald|amber|red|purple|green|yellow)-(?:50|100|200)\b|\btext-white\b|#fff(?:fff)?\b/i

describe('theme tokens', () => {
  it('exports dark palette, radii, gaps and rail constraints', () => {
    expect(themeTokens.background).toBe('#0B0C0A')
    expect(themeTokens.accent).toBe('#B6F23A')
    expect(themeTokens.windowRadius).toBeGreaterThanOrEqual(20)
    expect(themeTokens.windowRadius).toBeLessThanOrEqual(24)
    expect(themeTokens.cardRadius).toBe(12)
    expect(themeTokens.gap).toBe(8)
    expect(themeTokens.sidebarWidth).toBeLessThanOrEqual(64)
    expect(themeTokens.maxFontSize).toBeLessThanOrEqual(14)
    expect(themeTokens.colors.background).toBe(themeTokens.background)
    expect(themeTokens.colors.accent).toBe(themeTokens.accent)
  })

  it('keeps index.css dark with matching css variables', () => {
    const css = readFileSync(join(srcDir, 'index.css'), 'utf8')
    expect(css).toContain(`--background: ${themeTokens.cssVariables.background}`)
    expect(css).toContain(`--card: ${themeTokens.cssVariables.card}`)
    expect(css).toContain(`--primary: ${themeTokens.cssVariables.primary}`)
    expect(css).toContain(`--radius-window: ${themeTokens.windowRadius}px`)
    expect(css).toContain(`--radius: ${themeTokens.cardRadius}px`)
    expect(css).toContain(`--gap: ${themeTokens.gap}px`)
    expect(css).toContain(`--sidebar-width: ${themeTokens.sidebarWidth}px`)
    expect(css).toContain('#0b0c0a')
    expect(css).toMatch(/font-size:\s*14px/)
    expect(css).not.toMatch(FORBIDDEN_BACKGROUNDS)
    expect(css).not.toMatch(/0 0% 100%|hsl\(0 0% 100%\)/i)
  })

  it('has no white backgrounds in component classes', () => {
    const offenders: string[] = []
    for (const file of collectSourceFiles(srcDir)) {
      const content = readFileSync(file, 'utf8')
      if (FORBIDDEN_BACKGROUNDS.test(content)) {
        offenders.push(file)
      }
    }
    expect(offenders).toEqual([])
  })

  it('renders tables without vertical cell borders', () => {
    const table = readFileSync(join(srcDir, 'components/ui/table.tsx'), 'utf8')
    expect(table).not.toMatch(/(?:^|[\s"'`])(?:border-[lr](?:\b|-)|border-x\b|divide-[xy]\b)/m)
    expect(table).not.toMatch(/rounded-(?:l|r)\b/)
  })
})
