// Owner: U1. Routes are part of the contract.
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import Shell from './Shell'
import Home from '../screens/Home'
import ProjectList from '../screens/ProjectList'
import Group from '../screens/Group'
import Upload from '../screens/Upload'
import ProjectShell from '../project/ProjectShell'
import LogIn from '../screens/LogIn'
import SetPassword from '../screens/SetPassword'
import { API } from '../projects'
import { homePath, screenShown } from '../lib/truth'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {API && <Route path="/logga-in" element={<LogIn />} />}
        {API && <Route path="/losenord" element={<SetPassword />} />}
        <Route element={<Shell />}>
          {screenShown('home') && <Route path="/" element={<Home />} />}
          {screenShown('group') && <Route path="/koncern" element={<Group />} />}
          <Route path="/projekt" element={<ProjectList />} />
          {screenShown('upload') && <Route path="/nytt" element={<Upload />} />}
          <Route path="/p/:id" element={<Navigate to="oversikt" replace />} />
          <Route path="/p/:id/:tab" element={<ProjectShell />} />
          <Route path="*" element={<Navigate to={homePath()} replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
