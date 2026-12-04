import {
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  H3,
  Pill,
  Stack,
  Stat,
  Table,
  Text,
  useHostTheme,
} from "cursor/canvas";

type Row = {
  item: string;
  status: "已满足" | "部分" | "未做" | "阻断";
  note: string;
};

const MUST: Row[] = [
  {
    item: "智能体驱动生成应用（非纯聊天）",
    status: "已满足",
    note: "一句话 → Mike 简报 → Alex 赛马生成单页 HTML → iframe 预览",
  },
  {
    item: "可视化展示可运行应用",
    status: "已满足",
    note: "右侧预览 + 下载 HTML 可单独打开自检",
  },
  {
    item: "真实交互（非纯静态）",
    status: "已满足",
    note: "看板拖拽/主页编辑/房贷计算等示例与生成页均有控件",
  },
  {
    item: "数据持久化",
    status: "已满足",
    note: "项目/版本在 SQLite+cookie；预览用沙箱 srcDoc + postMessage 把 localStorage 托到壳，刷新工作台可保留；下载 HTML 仍可独立验证",
  },
  {
    item: "基本使用流程（初始化/主流程）",
    status: "已满足",
    note: "匿名工作区 cookie 即初始化；生成→预览→迭代闭环完整；无注册符合题目",
  },
  {
    item: "至少一个延展能力",
    status: "已满足",
    note: "赛马、对话迭代、版本切换、分享链接、下载、无 Key mock",
  },
  {
    item: "可测试在线链接（非 localhost）",
    status: "已满足",
    note: "https://yiye-production.up.railway.app · Railway + /data 卷 · COOKIE_SECURE=1",
  },
  {
    item: "GitHub public 源码",
    status: "已满足",
    note: "https://github.com/bucolicmen-ops/yiye · public · .env 未入库",
  },
  {
    item: "说明文档（思路/完成度/扩展）",
    status: "已满足",
    note: "说明.md 已填链接，赛马/取舍与实现对齐，含可选账单指引",
  },
];

const BONUS: Row[] = [
  {
    item: "赛马模式（多路并行+打分择优）",
    status: "已满足",
    note: "视觉/交互两路并行，确定性打分择优，对话内可对照切换",
  },
  {
    item: "对话式迭代",
    status: "已满足",
    note: "有 Key 可按意见重生成；无 Key 仅主色；截断会压缩上下文并抬高 max_tokens 重试",
  },
  {
    item: "历史版本 / 项目列表",
    status: "已满足",
    note: "工作台列表 + 对话内版本卡 + 回退",
  },
  {
    item: "一键导出 / 分享",
    status: "已满足",
    note: "下载 HTML + /s/{token} 公开分享",
  },
  {
    item: "Atoms 风格 UI",
    status: "部分",
    note: "ThinkPanel、版本卡、吸底输入、预览圆角已对齐；非像素级复刻",
  },
  {
    item: "无 Key / 断网可演示",
    status: "已满足",
    note: "mock 示例页 + 冷却/锁",
  },
  {
    item: "提交 AI 账单作加分",
    status: "部分",
    note: "说明.md 已写截图指引与粘贴位置；需候选人本机导出后贴飞书",
  },
];

const FIXES: Row[] = [
  {
    item: "部署 Railway + 持久卷 DATA_DIR",
    status: "已满足",
    note: "线上已挂 /data，健康检查与主流程已跑通",
  },
  {
    item: "git public 仓库",
    status: "已满足",
    note: "bucolicmen-ops/yiye · .gitignore 排除 .env",
  },
  {
    item: "说明.md 与回收处",
    status: "部分",
    note: "文档已就绪；飞书副本粘贴 + 发 HR 仍是人工最后一步",
  },
  {
    item: "赛马（创新性）",
    status: "已满足",
    note: "generate 并行 A/B + 打分择优已上线",
  },
  {
    item: "预览内 localStorage",
    status: "已满足",
    note: "沙箱不放 allow-same-origin；存储经 postMessage 落在壳 localStorage",
  },
  {
    item: "手机流量打开线上链接",
    status: "部分",
    note: "移动视口已验；真机蜂窝网需本人再点一次",
  },
];

function toneOf(status: Row["status"]) {
  if (status === "已满足") return "success" as const;
  if (status === "部分") return "warning" as const;
  if (status === "阻断") return "deleted" as const;
  return "neutral" as const;
}

export default function YiyeExamGapAudit() {
  const theme = useHostTheme();
  const block = MUST.filter((r) => r.status === "阻断").length;
  const ok = MUST.filter((r) => r.status === "已满足").length;
  const partial = [...MUST, ...BONUS, ...FIXES].filter((r) => r.status === "部分").length;

  return (
    <Stack gap={20} style={{ padding: 20 }}>
      <Stack gap={8}>
        <H1>笔试对照审计：题目 × 避坑指南 × 一页（现状）</H1>
        <Text tone="secondary">
          更新于线上已部署、public 仓已同步、赛马已恢复之后。提交阻断项已清；剩余主要是飞书回收与可选账单截图。
        </Text>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value={String(ok)} label="硬性已满足" tone="success" />
        <Stat value={String(block)} label="提交阻断" tone="success" />
        <Stat value={String(partial)} label="部分对齐" tone="warning" />
        <Stat value="赛马" label="创新亮点" tone="success" />
      </Grid>

      <Callout tone="success" title="交付铁律已过">
        在线链接与 GitHub public 均已具备。现在优先：飞书副本粘贴链接 → 可选贴账单 → 发给 HR。
      </Callout>

      <Stack gap={12}>
        <H2>一、题目硬性要求</H2>
        <Table
          headers={["要求", "状态", "对照说明"]}
          rows={MUST.map((r) => [r.item, r.status, r.note])}
        />
      </Stack>

      <Stack gap={12}>
        <H2>二、指南延展 / 加分项</H2>
        <Table
          headers={["能力", "状态", "对照说明"]}
          rows={BONUS.map((r) => [r.item, r.status, r.note])}
        />
      </Stack>

      <Stack gap={12}>
        <H2>三、问题清单（已处理 / 残留）</H2>
        <Grid columns={1} gap={10}>
          {FIXES.map((f) => (
            <Card key={f.item}>
              <CardHeader
                trailing={
                  <Pill tone={toneOf(f.status)} active={f.status !== "未做"}>
                    {f.status}
                  </Pill>
                }
              >
                <Text weight="semibold">{f.item}</Text>
              </CardHeader>
              <CardBody>
                <Text>{f.note}</Text>
              </CardBody>
            </Card>
          ))}
        </Grid>
      </Stack>

      <Divider />

      <Stack gap={10}>
        <H2>四、评分维度对照</H2>
        <H3>完成度</H3>
        <Text>本地与线上主流程可用；赛马 + 迭代 + 分享闭环完整。</Text>
        <H3>工程思维</H3>
        <Text>单文件 HTML + SQLite + mock 兜底 + 截断重试；说明与实现对齐。</Text>
        <H3>用户体验</H3>
        <Text>Atoms 风工作台；预览存储不再因去掉 same-origin 而一刷新就丢。</Text>
        <H3>创新性</H3>
        <Text>两路赛马打分择优是当前主亮点。</Text>
        <H3>可交付性</H3>
        <Text>
          Dockerfile / README / 测试 / public 仓 / 活链接齐全；差飞书粘贴与可选账单截图。
        </Text>
      </Stack>

      <Callout tone="info" title="提交前只剩人工步">
        1) 飞书创建副本（标题写名字）→ 4. 回收处贴链接与说明；2) 可选贴 AI
        账单截图；3) 真机流量再点一次线上链接；4) 把文档发给对接 HR。
      </Callout>

      <Text tone="secondary" style={{ fontFamily: theme.font.mono, fontSize: 12 }}>
        源：deepwisdom.feishu.cn wiki EHf8… · https://github.com/bucolicmen-ops/yiye ·
        https://yiye-production.up.railway.app
      </Text>
    </Stack>
  );
}
