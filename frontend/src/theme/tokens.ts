export const themeTokens = {
  background: '#0B0C0A',
  surface: '#121310',
  foreground: '#E8EAE4',
  accent: '#B6F23A',
  accentForeground: '#0B0C0A',
  muted: '#1A1C17',
  mutedForeground: '#9AA093',
  danger: '#F04438',
  destructive: '#F04438',
  destructiveForeground: '#0B0C0A',
  border: '#1E201B',
  borderSubtle: 'rgba(255, 255, 255, 0.06)',
  input: '#2A2D26',
  ring: '#B6F23A',
  sidebar: '#10110E',
  windowRadius: 22,
  cardRadius: 12,
  gap: 8,
  sidebarWidth: 56,
  maxFontSize: 14,
  colors: {
    background: '#0B0C0A',
    surface: '#121310',
    foreground: '#E8EAE4',
    accent: '#B6F23A',
    danger: '#F04438',
    border: '#1E201B',
  },
  radii: {
    window: 22,
    card: 12,
  },
  typography: {
    maxFontSize: 14,
  },
  layout: {
    sidebarWidth: 56,
    gap: 8,
  },
  table: {
    verticalLines: false,
  },
  cssVariables: {
    background: '90 9.1% 4.3%',
    card: '80 8.6% 6.9%',
    foreground: '80 12.5% 90.6%',
    primary: '79.6 87.6% 58.8%',
    muted: '84 9.8% 10%',
    mutedForeground: '87.7 6.4% 60.2%',
    destructive: '3.9 86% 58%',
    border: '84 8.5% 11.6%',
    input: '85.7 8.4% 16.3%',
    sidebar: '80 9.7% 6.1%',
  },
} as const

export const tokens = themeTokens

export type ThemeTokens = typeof themeTokens
