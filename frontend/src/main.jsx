import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import "./theme.css";
import { installAutoZoom } from "./lib/autoZoom.js";
import { applySkin, getSkin } from "./lib/skin.js";

installAutoZoom(); // D-128
applySkin(getSkin()); // D-199: پیش از نمایش، تا صفحه یک لحظه سفید نشود

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);
