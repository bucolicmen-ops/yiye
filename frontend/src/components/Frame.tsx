import { Version, previewUrl } from "../api";

export function Frame({ projectId, version }: { projectId: string; version: Version }) {
  return (
    <iframe
      title={"预览 " + version.label}
      sandbox="allow-scripts allow-forms"
      src={previewUrl(projectId, version.id)}
    />
  );
}
