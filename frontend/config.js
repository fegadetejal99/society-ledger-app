// Standalone frontend configuration — auto-targets the same host on port 8080
// so opening the UI from a phone on your Wi-Fi (e.g. http://192.168.1.3:3000) works automatically.
const apiHost = window.location.hostname || "127.0.0.1";
const apiProtocol = window.location.protocol === "https:" ? "https:" : "http:";
window.APP_CONFIG = {
  API_BASE_URL: `${apiProtocol}//${apiHost}:8080`,
};
