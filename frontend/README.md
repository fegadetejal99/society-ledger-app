# frontend

Standalone static web UI for `society-ledger-app`. Has **zero build step** and communicates exclusively with the REST API configured in [`config.js`](./config.js).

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
