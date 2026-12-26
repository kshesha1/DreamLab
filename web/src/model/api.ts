import type { components } from "./api.gen";

/** Transport types, generated from docs/studio/openapi.json. */
export type Api = components["schemas"];
export type Metric = Api["Measured"] | Api["Absent"];
export type Study = Api["Study"];
export type Snapshot = Api["Snapshot"];
export type TaskResult = Api["TaskResult"];
export type ItemRow = Api["ItemRow"];
export type Explanation = Api["ExplanationView"];
export type TableName = Api["TableRequest"]["table"];
export type TablePage = Api["TablePage"];
export type Arm = Api["ArmRef"];
export type Job = Api["JobView"];
export type RunDetail = Api["RunDetail"];
export type RunSummary = Api["RunSummary"];
