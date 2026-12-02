import '@testing-library/jest-dom/vitest'

// jsdom does not implement scrolling; TanStack Router calls it on navigation.
window.scrollTo = () => undefined
