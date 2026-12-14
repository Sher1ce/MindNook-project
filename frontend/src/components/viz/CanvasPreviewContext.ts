import { createContext } from "react";

export const CanvasPreviewContext = createContext<{
  streaming?: boolean;
  regenerate?: () => void;
  sendFixPrompt?: (prompt: string) => void;
}>({});
