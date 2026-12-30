/** toast.js — dismissible notification component. */

let _container = null;

function container() {
  if (_container) return _container;
  _container = Object.assign(document.createElement("div"), {
    id: "toast-root",
  });
  Object.assign(_container.style, {
    position: "fixed",
    top: "1rem",
    right: "1rem",
    zIndex: "9999",
    display: "flex",
    flexDirection: "column",
    gap: "0.5rem",
  });
  document.body.appendChild(_container);
  return _container;
}

export function toast(message, type = "info", ms = 4000) {
  const colors = { info: "#3b82f6", success: "#22c55e", error: "#ef4444" };
  const el = document.createElement("div");
  el.textContent = message;
  Object.assign(el.style, {
    background: colors[type] ?? colors.info,
    color: "white",
    padding: "0.75rem 1.1rem",
    borderRadius: "6px",
    fontSize: "0.9rem",
    boxShadow: "0 2px 10px rgba(0,0,0,0.18)",
    maxWidth: "340px",
    cursor: "pointer",
  });
  el.addEventListener("click", () => el.remove());
  container().appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.2s";
    setTimeout(() => el.remove(), 220);
  }, ms);
}

export const toastError = (msg) => toast(msg, "error");
export const toastSuccess = (msg) => toast(msg, "success");
