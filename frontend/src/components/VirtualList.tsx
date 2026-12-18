import { useEffect, useRef, type ReactNode } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'

import { cn } from '@/lib/utils'

export interface VirtualListProps<T> {
  items: T[]
  estimateSize?: number
  className?: string
  ariaLabel?: string
  role?: string
  renderItem: (item: T, index: number) => ReactNode
  getKey?: (item: T, index: number) => string | number
  onEndReached?: () => void
  endReachedThreshold?: number
}

export function VirtualList<T>({
  items,
  estimateSize = 48,
  className,
  ariaLabel,
  role,
  renderItem,
  getKey,
  onEndReached,
  endReachedThreshold = 4,
}: VirtualListProps<T>) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => estimateSize,
    overscan: 5,
    getItemKey: (index) => (getKey ? getKey(items[index], index) : index),
  })
  const virtualItems = virtualizer.getVirtualItems()
  const lastIndex = virtualItems[virtualItems.length - 1]?.index ?? -1

  useEffect(() => {
    if (!onEndReached || items.length === 0) {
      return
    }
    if (lastIndex >= items.length - 1 - endReachedThreshold) {
      onEndReached()
    }
  }, [lastIndex, items.length, endReachedThreshold, onEndReached])

  return (
    <div
      ref={scrollRef}
      role={role}
      aria-label={ariaLabel}
      className={cn('overflow-auto', className)}
    >
      <div style={{ height: `${virtualizer.getTotalSize()}px`, position: 'relative', width: '100%' }}>
        {virtualItems.map((virtualItem) => (
          <div
            key={virtualItem.key}
            data-index={virtualItem.index}
            style={{
              position: 'absolute',
              top: 0,
              left: 0,
              width: '100%',
              transform: `translateY(${virtualItem.start}px)`,
            }}
          >
            {renderItem(items[virtualItem.index], virtualItem.index)}
          </div>
        ))}
      </div>
    </div>
  )
}
