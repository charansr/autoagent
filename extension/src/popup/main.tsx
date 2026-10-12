import { createRoot } from "react-dom/client";
import "../sidebar/styles.css";
import { Popup } from "./Popup";

createRoot(document.getElementById("root")!).render(<Popup />);
