import { useEffect, useState } from "react";

export default function App() {
  const [status, setStatus] = useState(null);
  const [settings, setSettings] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([
      fetch("/api/status").then((r) => r.json()),
      fetch("/api/settings").then((r) => r.json()),
    ])
      .then(([st, se]) => {
        setStatus(st);
        setSettings(se);
      })
      .catch(() => setError("Cannot reach the backend. Is uvicorn running?"));
  }, []);

  return (
    <div style={{ maxWidth: 800, margin: "2rem auto", fontFamily: "sans-serif" }}>
      <h1>Swing Signals</h1>

      {error && <p style={{ color: "crimson" }}>{error}</p>}

      {status && (
        <div style={{ padding: "0.75rem 1rem", background: "#f3f4f6", borderRadius: 8 }}>
          <div>Data last updated: {status.data_last_updated ?? "never"}</div>
          <div>Market filter: {status.market_filter}</div>
          <strong>{status.message}</strong>
        </div>
      )}

      {settings && (
        <>
          <h2>Settings</h2>
          <table cellPadding="6">
            <tbody>
              {Object.entries(settings).map(([k, v]) => (
                <tr key={k}>
                  <td>{k}</td>
                  <td>{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <div>Data last updated: {status.data_last_updated ?? "never"}</div>
      <div>
        Stocks tracked: {status.stocks} · Candles stored: {status.candles?.toLocaleString()}
      </div>
    </div>
  );
}