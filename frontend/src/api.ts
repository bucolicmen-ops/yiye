export type Check = { name: string; ok: boolean; points: number };

export type Score = {
  total: number;
  checks: Check[];
  bytes: number;
  fallback?: string;
};

export type Version = {
  id: string;
  label: string;
  source: string;
  lane: string | null;
  batch_id: string | null;
  provider: string;
  score: Score | null;
  share_token: string | null;
  created_at: string;
};

export type BriefPayload = {
  audience: string;
  goal: string;
  preferences: string[];
};

export type StepItem = {
  name: string;
  detail: string;
  ok: boolean;
  kind?: string;
  extras?: string[];
};

export type StepsPayload = {
  steps: StepItem[];
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  author: string;
  kind: string;
  content: string;
  payload: BriefPayload | StepsPayload | null;
  created_at: string;
};

export type ProjectSummary = {
  id: string;
  title: string;
  prompt: string;
  status: string;
  active_version_id: string | null;
  error: string | null;
  updated_at: string;
};

export type Project = ProjectSummary & {
  created_at: string;
  messages: Message[];
  versions: Version[];
};

export type Config = {
  llm_configured: boolean;
  model: string | null;
  provider: string;
};

export type Bootstrap = {
  workspace_id: string;
  config: Config;
  projects: ProjectSummary[];
  project: Project | null;
};

async function readError(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data.detail === "string") {
      if (data.detail === "Method Not Allowed") {
        return "接口方法不支持，请强刷后再试";
      }
      return data.detail;
    }
  } catch {
    /* 非 JSON 错误页 */
  }
  if (response.status === 405) return "接口方法不支持，请强刷后再试";
  return "请求失败（" + response.status + "）";
}

async function request<T>(path: string, init?: RequestInit, retry = true): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (response.status === 401 && retry && path !== "/api/workspace") {
    await ensureWorkspace();
    return request<T>(path, init, false);
  }
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<T>;
}

export async function ensureWorkspace(): Promise<void> {
  const response = await fetch("/api/workspace", { method: "POST", credentials: "same-origin" });
  if (!response.ok) throw new Error(await readError(response));
}

async function bootstrapLegacy(projectId?: string | null): Promise<Bootstrap> {
  await ensureWorkspace();
  const [config, projects] = await Promise.all([getConfig(), listProjects()]);
  let project: Project | null = null;
  if (projectId) {
    try {
      project = await getProject(projectId);
    } catch {
      project = null;
    }
  }
  return {
    workspace_id: "",
    config,
    projects,
    project,
  };
}

export async function bootstrap(projectId?: string | null): Promise<Bootstrap> {
  try {
    return await request<Bootstrap>(
      "/api/bootstrap",
      {
        method: "POST",
        body: JSON.stringify({ project_id: projectId || null }),
      },
      false,
    );
  } catch (err) {
    // Old workers / transient routing can reject POST /api/bootstrap with 405.
    try {
      return await bootstrapLegacy(projectId);
    } catch {
      throw err;
    }
  }
}

export function getConfig(): Promise<Config> {
  return request<Config>("/api/system/config");
}

export async function listProjects(): Promise<ProjectSummary[]> {
  const data = await request<{ projects: ProjectSummary[] }>("/api/projects");
  return data.projects;
}

export function createProject(prompt: string): Promise<Project> {
  return request<Project>("/api/projects", {
    method: "POST",
    body: JSON.stringify({ prompt }),
  });
}

export function getProject(id: string): Promise<Project> {
  return request<Project>("/api/projects/" + id);
}

export function generateProject(id: string): Promise<Project> {
  return request<Project>("/api/projects/" + id + "/generate", { method: "POST" });
}

export function selectVersion(id: string, versionId: string): Promise<Project> {
  return request<Project>("/api/projects/" + id + "/select", {
    method: "POST",
    body: JSON.stringify({ version_id: versionId }),
  });
}

export function iterateProject(id: string, instruction: string): Promise<Project> {
  return request<Project>("/api/projects/" + id + "/iterate", {
    method: "POST",
    body: JSON.stringify({ instruction }),
  });
}

export function renameProject(id: string, title: string): Promise<Project> {
  return request<Project>("/api/projects/" + id, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export function deleteProject(id: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/projects/" + id, { method: "DELETE" });
}

export function previewUrl(projectId: string, versionId: string): string {
  return "/api/projects/" + projectId + "/versions/" + versionId + "/raw";
}

export function downloadUrl(projectId: string, versionId: string): string {
  return "/api/projects/" + projectId + "/versions/" + versionId + "/download";
}

export function shareUrl(token: string): string {
  return window.location.origin + "/s/" + token;
}
