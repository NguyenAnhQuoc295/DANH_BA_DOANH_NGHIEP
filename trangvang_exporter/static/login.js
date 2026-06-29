const loginForm = document.querySelector("#loginForm");
const usernameInput = document.querySelector("#loginUsername");
const passwordInput = document.querySelector("#loginPassword");
const rememberInput = document.querySelector("#loginRemember");
const togglePassword = document.querySelector("#togglePassword");
const loginSubmit = document.querySelector("#loginSubmit");
const loginMessage = document.querySelector("#loginMessage");

function nextUrl() {
  const params = new URLSearchParams(window.location.search);
  const next = params.get("next");
  if (next && next.startsWith("/") && !next.startsWith("//")) return next;
  return "/";
}

function setMessage(message, type = "") {
  loginMessage.textContent = message;
  loginMessage.className = `login-message ${type ? `is-${type}` : ""}`;
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || "Không thể đăng nhập lúc này");
  }
  return data;
}

togglePassword.addEventListener("click", () => {
  const visible = passwordInput.type === "text";
  passwordInput.type = visible ? "password" : "text";
  togglePassword.setAttribute("aria-label", visible ? "Hiện mật khẩu" : "Ẩn mật khẩu");
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = usernameInput.value.trim();
  const password = passwordInput.value;

  if (!username || !password) {
    setMessage("Vui lòng nhập tài khoản và mật khẩu.", "error");
    return;
  }

  loginSubmit.disabled = true;
  setMessage("Đang xác thực...", "loading");

  try {
    await postJson("/api/auth/login", {
      username,
      password,
      remember: rememberInput.checked,
    });
    setMessage("Đăng nhập thành công.", "ok");
    window.location.assign(nextUrl());
  } catch (error) {
    passwordInput.value = "";
    passwordInput.focus();
    setMessage(error.message, "error");
  } finally {
    loginSubmit.disabled = false;
  }
});

usernameInput.focus();
