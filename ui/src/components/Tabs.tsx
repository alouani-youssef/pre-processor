import { NavLink } from 'react-router-dom'

export interface TabItem {
  to: string
  label: string
}

export function Tabs({ items }: { items: TabItem[] }) {
  return (
    <nav className="tabs" aria-label="Sections">
      {items.map((item) => (
        <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive ? 'tab active' : 'tab')}>
          {item.label}
        </NavLink>
      ))}
    </nav>
  )
}
