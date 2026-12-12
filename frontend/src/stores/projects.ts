import { create } from 'zustand';
import { invalidateCache, safeFetch } from '../utils/requestDedup';

export type ProjectPlanningStatus = 'planned' | 'in_progress' | 'paused' | 'completed' | 'cancelled';
export type ProjectPriority = 'urgent' | 'high' | 'medium' | 'low' | 'none';

export interface Project {
  id: number; owner_id: string; workspace_id?: number; lead_kind?: 'member' | 'agent' | 'team' | 'squad' | null; lead_id?: string | null; lead_name?: string; name: string;
  requirement_raw: string; requirement_type: string;
  parsed_summary: string; agent_id: number | null;
  workflow_id: number | null; status: string;
  description?: string | null; icon?: string | null; priority?: ProjectPriority;
  planning_status?: ProjectPlanningStatus; start_date?: string | null; due_date?: string | null;
  visibility?: 'private' | 'public';
  can_use?: boolean;
  memory_space?: { id: number; project_id: number; owner_id: string; name: string; description?: string; visibility: 'private' | 'public' } | null;
  resources?: ProjectResource[];
  orchestration_id?: number | null;  // 后端 project.py:19 已有；类型此前漏列
  created_at: string; updated_at: string;
}

export interface ProjectResource {
  id: number; project_id: number; type: 'github_repo' | 'local_directory'; url: string; ref: string;
  label?: string | null; position?: number;
  default_branch_hint: string; executor_id?: string | null; execution_mode?: 'in_place' | 'worktree';
  path_configured?: boolean | null; created_by: string; created_at: string | null;
}

interface ProjectsState {
  projects: Project[]; loading: boolean; loadError: boolean;
  fetchProjects: () => Promise<void>;
  createProject: (data: any) => Promise<Project | null>;
  deleteProject: (id: number) => Promise<boolean>;
}

export const useProjects = create<ProjectsState>((set) => ({
  projects: [], loading: false, loadError: false,
  fetchProjects: async () => {
    set({ loading: true, loadError: false });
    const result = await safeFetch('/api/projects');
    if (!result.ok || !Array.isArray(result.data?.projects)) {
      set({ loading: false, loadError: true });
      return;
    }
    set({ projects: result.data.projects, loading: false, loadError: false });
  },
  createProject: async (payload) => {
    const res = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    if (!res.ok) {
      let detail = `项目创建失败（${res.status}）`;
      try {
        const body = await res.json();
        if (typeof body?.detail === 'string' && body.detail.trim()) detail = body.detail;
      } catch { /* 保留状态码作为可读错误 */ }
      throw new Error(detail);
    }
    const p = await res.json();
    invalidateCache('/api/projects');
    set((s) => ({ projects: [p, ...s.projects] }));
    return p;
  },
  deleteProject: async (id) => {
    const res = await fetch(`/api/projects/${id}`, { method: 'DELETE' });
    if (!res.ok) return false;
    invalidateCache('/api/projects');
    set((s) => ({ projects: s.projects.filter((p) => p.id !== id) }));
    return true;
  },
}));
