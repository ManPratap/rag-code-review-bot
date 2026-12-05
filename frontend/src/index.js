import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './index.css'

// Note: this file is .js (not .jsx) to match the intended project layout.
// Vite's default esbuild loader only parses JSX syntax inside .jsx files,
// so we use React.createElement directly here instead of JSX tags —
// everything under src/pages and src/components stays .jsx and can use
// normal JSX freely.
ReactDOM.createRoot(document.getElementById('root')).render(
  React.createElement(
    React.StrictMode,
    null,
    React.createElement(
      BrowserRouter,
      null,
      React.createElement(App)
    )
  )
)
