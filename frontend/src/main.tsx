import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './styles.css'
import './theme.css' // 見た目の層（色の調子は保ったまま、立体感・動き・角丸を足す）。styles.css のあとに読み込む

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
