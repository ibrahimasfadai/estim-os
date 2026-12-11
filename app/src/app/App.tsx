// Owner: U1. Routes are part of the contract (see docs/PLAN.md).
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import Shell from './Shell'
import Home from '../screens/Home'
import ProjectList from '../screens/ProjectList'
import Group from '../screens/Group'
import Upload from '../screens/Upload'
import Reading from '../screens/Reading'
import ProjectShell from '../project/ProjectShell'
import { homePath, screenShown } from '../lib/truth'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          {screenShown('home') && <Route path="/" element={<Home />} />}
          {screenShown('group') && <Route path="/koncern" element={<Group />} />}
          <Route path="/projekt" element={<ProjectList />} />
          {screenShown('upload') && <Route path="/nytt" element={<Upload />} />}
          {screenShown('reading') && <Route path="/nytt/las" element={<Reading />} />}
          <Route path="/p/:id" element={<Navigate to="oversikt" replace />} />
          <Route path="/p/:id/:tab" element={<ProjectShell />} />
          <Route path="*" element={<Navigate to={homePath()} replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
