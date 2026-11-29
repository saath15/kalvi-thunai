import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AppShell } from "@/app/Shell";
import { About, EvaluationGate } from "@/components/Evaluation";
import AdminLibrary from "@/screens/AdminLibrary";
import Intro from "@/screens/Intro";
import Lessons from "@/screens/Lessons";
import Overview from "@/screens/Overview";
import Sessions from "@/screens/Sessions";
import Exercises from "@/screens/Exercises";
import Revise from "@/screens/Revise";
import { CoachPage, NotesPage, TodosPage } from "@/screens/StudyPages";
import Login from "@/screens/Login";
import { VoiceHelp } from "@/screens/Placeholders";
import { DoubtPage } from "@/screens/DoubtPage";
import { Progress } from "@/screens/ProgressPage";
import { Reports } from "@/screens/Reports";
import Profiles from "@/screens/Profiles";
import Settings from "@/screens/Settings";
import SignIn from "@/screens/SignIn";
import Signup from "@/screens/Signup";
import Splash, { LaunchGate, SplashView } from "@/screens/Splash";
import { useSession } from "@/state/session";

/** App routes need a logged-in student; otherwise go to the picker. */
function RequireStudent({ children }: { children: ReactNode }) {
  const { me, loading } = useSession();
  if (loading) return <SplashView />;
  if (!me) return <Navigate to="/profiles" replace />;
  return <>{children}</>;
}

/** An old lesson link now opens the talk on that topic. */
function OldLessonLink() {
  const topic = new URLSearchParams(useLocation().search).get("topic");
  return <Navigate to={topic ? `/app/talk?topic=${encodeURIComponent(topic)}` : "/app/talk"} replace />;
}

/** Fade/slide between top-level screens (~300 ms), like the reference app. */
function Screen({ children }: { children: ReactNode }) {
  const reduce = useReducedMotion();
  return (
    <motion.div initial={reduce ? { opacity: 0 } : { opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={reduce ? { opacity: 0 } : { opacity: 0, x: -20 }} transition={{ duration: 0.3, ease: [0.2, 0, 0, 1] }}>
      {children}
    </motion.div>
  );
}

export default function App() {
  const { loading } = useSession();
  return (
    <LaunchGate loading={loading}>
      <AppRoutes />
    </LaunchGate>
  );
}

function AppRoutes() {
  const loc = useLocation();
  const top = loc.pathname.startsWith("/app") ? "/app" : loc.pathname;
  // The 18+ gate (evaluation prototype only) covers everything except /about and the admin page.
  const ungated = loc.pathname === "/about" || loc.pathname.startsWith("/admin");
  const routes = (
    <AnimatePresence mode="wait" initial={false}>
      <Routes location={loc} key={top}>
        <Route path="/" element={<Splash />} />
        <Route path="/intro" element={<Screen><Intro /></Screen>} />
        <Route path="/profiles" element={<Screen><Profiles /></Screen>} />
        <Route path="/signup" element={<Screen><Signup /></Screen>} />
        <Route path="/login/:id" element={<Screen><Login /></Screen>} />
        <Route path="/signin" element={<Screen><SignIn /></Screen>} />
        <Route path="/admin" element={<AdminLibrary />} />
        <Route path="/about" element={<About />} />
        <Route path="/app" element={<RequireStudent><AppShell /></RequireStudent>}>
          <Route index element={<Navigate to="home" replace />} />
          <Route path="home" element={<Overview />} />
          <Route path="learn" element={<Navigate to="/app/home" replace />} />
          <Route path="lessons" element={<Lessons />} />
          <Route path="lesson" element={<OldLessonLink />} />
          <Route path="talk" element={<Sessions live />} />
          <Route path="chat" element={<Navigate to="/app/talk" replace />} />
          <Route path="doubt" element={<DoubtPage />} />
          <Route path="revise" element={<Revise />} />
          <Route path="progress" element={<Progress />} />
          <Route path="reports" element={<Reports />} />
          <Route path="settings" element={<Settings />} />
          <Route path="todos" element={<TodosPage />} />
          <Route path="exercises" element={<Exercises />} />
          <Route path="coach" element={<CoachPage />} />
          <Route path="notes" element={<NotesPage />} />
          <Route path="history" element={<Sessions />} />
          <Route path="history/:id" element={<Sessions />} />
          <Route path="help" element={<VoiceHelp />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AnimatePresence>
  );
  return ungated ? routes : <EvaluationGate>{routes}</EvaluationGate>;
}
