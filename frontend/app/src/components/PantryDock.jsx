import { NavLink } from 'react-router-dom'
import { APP_VERSION } from '../lib/appVersion.js'
import { CartIcon, ChartIcon, FridgeIcon, HouseIcon, LogoMark, PlusIcon, UtensilsIcon } from './icons.jsx'

const TABS = [
  { key: 'today', title: 'Сегодня', icon: <HouseIcon />, path: '/' },
  { key: 'pantry', title: 'Кладовая', icon: <FridgeIcon />, path: '/pantry' },
  { key: 'menu', title: 'Меню', icon: <UtensilsIcon />, path: '/menu' },
  { key: 'shopping', title: 'Покупки', icon: <CartIcon />, path: '/shopping' },
  { key: 'forecast', title: 'Аналитика', icon: <ChartIcon />, path: '/forecast' },
]

export function PantryDock({ onAdd, tabs = TABS, addLabel = 'Добавить продукт' }) {
  return (
    <div className="dock">
      <div className="dock__inner">
        {onAdd && (
          <div className="fab-group">
            <button className="fab" type="button" onClick={onAdd} aria-label={addLabel}>
              <PlusIcon />
            </button>
          </div>
        )}

        <div className="dock__panel">
          {tabs === TABS && <div className="dock__brand"><LogoMark />ПродуктыДома</div>}
          <nav
            id="app-navigation"
            tabIndex={-1}
            className="tabbar"
            style={{ '--tabbar-cols': tabs.length }}
            aria-label="Основная навигация"
          >
            {tabs.map((tab) => (
              <NavLink key={tab.key} to={tab.path} end
                className={({ isActive }) => `tab${isActive ? ' is-active' : ''}`}>
                {tab.icon}
                <span>{tab.title}</span>
              </NavLink>
            ))}
          </nav>

          {tabs !== TABS && <p className="dock__version">{APP_VERSION}</p>}
        </div>
      </div>
    </div>
  )
}
