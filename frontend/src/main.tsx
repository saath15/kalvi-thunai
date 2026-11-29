import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { MotionConfig } from "motion/react";
import { Toaster } from "sonner";
import { setNonce } from "get-nonce";
import "sonner/dist/styles.css"; // see sonnerStaticCss in vite.config.ts
import App from "./App";
import { SessionProvider } from "./state/session";
import { VoiceRoot } from "./state/VoiceRoot";
import "./index.css";
import "./theme-dark.css";
import { startTheme } from "./lib/theme";
import { applyLook } from "./screens/Settings";

applyLook();

// Libraries that must add a <style> tag at run time (dialog scroll lock, motion) sign it with the
// nonce the server put in the page, so the strict Content-Security-Policy accepts exactly those.
const meta = document.querySelector<HTMLMetaElement>('meta[name="csp-nonce"]')?.content;
const nonce = meta && !meta.startsWith("__") ? meta : undefined;
if (nonce) setNonce(nonce);

startTheme(); // the stored choice before the first paint

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <MotionConfig reducedMotion="user" nonce={nonce}>
        <SessionProvider>
          <VoiceRoot>
            <App />
            {/* Snackbars sit above the floating bottom bar on phones. */}
            <Toaster
              position="bottom-center"
              offset={110}
              toastOptions={{
                style: { borderRadius: 18, background: "#2d322c", color: "#eff2e9", border: "none", fontSize: 15 },
              }}
            />
          </VoiceRoot>
        </SessionProvider>
      </MotionConfig>
    </BrowserRouter>
  </StrictMode>,
);
