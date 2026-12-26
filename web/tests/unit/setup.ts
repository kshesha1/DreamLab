import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => { cleanup(); localStorage.clear(); });
class Watch { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", Watch);
vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }));
