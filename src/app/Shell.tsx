// Owner: U1. Sidebar + header + outlet.
import { Outlet } from 'react-router'
export default function Shell() { return <div style={{ display: 'flex', minHeight: '100vh' }}><main style={{ flex: 1 }}><Outlet /></main></div> }
