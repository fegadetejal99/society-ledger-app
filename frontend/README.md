# frontend

Standalone static web UI for `society-ledger-app`. Has **zero build step** and communicates exclusively with the REST API configured in [`config.js`](./config.js).

## Modules

- `components/` contains the shell, page templates, and modal markup loaded before app initialization.
- `css/` separates foundation, dashboard, shared components, dialogs, responsive rules, and Loans-specific styles.
- `js/` contains ordered classic scripts for state, translations, shared API/UI helpers, page behavior, and component loading in `bootstrap.js`.

## Configure Backend URL
Edit `frontend/config.js`:
```js
window.APP_CONFIG = {
  API_BASE_URL: "http://127.0.0.1:8080",
};
```

## Run
```bash
python3 -m http.server 3000
```
Then open **http://127.0.0.1:3000**.
