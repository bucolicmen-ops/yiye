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
  Row,
  Stack,
  Stat,
  Table,
  Text,
  useHostTheme,
} from "cursor/canvas";

type Finding = {
  id: string;
  severity: "高" | "中" | "低";
  area: string;
  title: string;
  detail: string;
  where: string;
};

const FINDINGS: Finding[] = [
  {
    id: "B1",
    severity: "高",
    area: "安全",
    title: "预览 iframe 的 sandbox 组合可逃逸到父页",
    detail:
      "Frame 使用 sandbox=\"allow-scripts allow-same-origin\"，预览 HTML 又同源托管。允许同源后，生成页脚本可访问 window.parent，构成对工作台 DOM 的 XSS。应用去掉 allow-same-origin，或把预览放到独立子域 / blob + 严格 CSP，并给父页加 frame-src 限制。",
    where: "frontend Frame.tsx；backend raw_version / shared_page CSP",
  },
  {
    id: "B2",
    severity: "高",
    area: "后端性能 / 成本",
    title: "列表与详情每次请求都会跑 _refresh_workspace",
    detail:
      "GET /api/projects 与 GET project 都会 merge 重复项、可能对多项目/多版本调用 llm.summarize_title、改写 HTML blurb。这是读路径上的写操作 + 可能的外部 LLM 调用，会拖慢首屏、产生意外费用，并在并发下互相踩库。",
    where: "backend/app.py _refresh_workspace；projects / project_detail",
  },
  {
    id: "B3",
    severity: "高",
    area: "并发",
    title: "生成/修改缺少可靠互斥",
    detail:
      "generate 仅用 status==generating 做软检查，无事务锁；iterate 甚至不检查 generating。双标签或连点可交错写版本与消息，留下半成品状态。应用 DB 条件更新（WHERE status!=generating）或项目级锁。",
    where: "generate / iterate；db.mark_project",
  },
  {
    id: "B4",
    severity: "中",
    area: "产品一致性",
    title: "文档与实现脱节：双线赛跑已死代码",
    detail:
      "README 仍写「并行两版再选用」。实际 generate 只走 _build_page；_build_lanes / _race_steps / _race_message 与 awaiting_choice 状态均为遗留。文档、测试命名（test_race_*）和死代码应统一清理或恢复产品行为。",
    where: "README.md；app.py LANES/_build_lanes；frontend STATUS",
  },
  {
    id: "B5",
    severity: "中",
    area: "数据完整性",
    title: "合并重复项目时丢掉对话消息",
    detail:
      "merge_duplicate_projects 把 versions/shares 迁到主项目后 DELETE 重复 project；messages 随 CASCADE 删除，未迁移。用户会丢 Mike/Alex 对话历史。",
    where: "backend/db.py merge_duplicate_projects",
  },
  {
    id: "B6",
    severity: "中",
    area: "打分",
    title: "拖拽分对所有品类一刀切",
    detail:
      "score_html 无条件给「支持拖拽排序」10 分。房贷/主页等无拖拽需求会被系统性压分，meets_minimum 虽不依赖它，但展示与选用逻辑若依赖 total 会偏差。",
    where: "backend/score.py",
  },
  {
    id: "B7",
    severity: "中",
    area: "运维",
    title: "无生成接口限流",
    detail:
      "workspace cookie 即可反复 generate/iterate。本地演示可接受；公网部署易被刷模型费用。建议按 workspace 做简单冷却或并发上限。",
    where: "generate / iterate",
  },
  {
    id: "B8",
    severity: "中",
    area: "前端状态",
    title: "长请求无取消、错误面偏窄",
    detail:
      "generate/iterate 期间离开项目或刷新依赖 busy 门闩；无 AbortController。401 会自动 ensureWorkspace 一次，但其它瞬时失败直接抛文案。删除当前项目后已清 URL，这点是好的。",
    where: "frontend/src/api.ts；App.tsx onCreate/onIterate",
  },
  {
    id: "B9",
    severity: "低",
    area: "后端结构",
    title: "init_db 双次调用与 app.py 过重",
    detail:
      "模块 import 与 lifespan 都 init_db。app.py 同时承担路由、赛跑遗留、标题迁移、步骤文案，单文件认知负担高，适合按 routes / services 拆。",
    where: "backend/app.py",
  },
  {
    id: "B10",
    severity: "低",
    area: "测试",
    title: "缺前端与安全向回归",
    detail:
      "backend unittest 覆盖 mock 生成、去重、分享等主路径较好；无 iframe sandbox/CSP、无前端组件、无 _refresh_workspace 副作用相关断言。",
    where: "backend/test_app.py；frontend 无测试",
  },
  {
    id: "B11",
    severity: "低",
    area: "前端结构",
    title: "threadOf 插入为 O(n·m)，App 仍偏胖",
    detail:
      "版本按时间戳插入消息流用双重扫描；项目变长后可预排序合并。组件已拆，但路由/持久化/业务仍堆在 App。",
    where: "frontend/src/App.tsx threadOf",
  },
  {
    id: "B12",
    severity: "低",
    area: "分享",
    title: "分享链接不可撤销、无过期",
    detail:
      "ensure_share 永久 token，知链者可一直打开该版 HTML。考试场景可接受；产品化需过期或吊销。",
    where: "db.ensure_share；/s/{token}",
  },
];

const STRENGTHS = [
  "工作区 cookie 哈希入库，项目按 workspace 隔离；分享链可不登录打开指定版",
  "模型失败可重试并回落 mocks；meets_minimum 卡住不可用页",
  "预览响应带 CSP；Cookie HttpOnly + SameSite=Lax，可开 Secure",
  "SQLite schema 简洁，外键级联清楚；测试覆盖创建/生成/重命名/删除/分享主路径",
  "前端 ?p= 恢复、ready 门闩、组件拆分与 UI token 收敛已完成一轮",
];

export default function YiyeFullCodeReview() {
  const theme = useHostTheme();
  const high = FINDINGS.filter((f) => f.severity === "高").length;
  const mid = FINDINGS.filter((f) => f.severity === "中").length;
  const low = FINDINGS.filter((f) => f.severity === "低").length;

  return (
    <Stack gap={20} style={{ padding: 20 }}>
      <Stack gap={8}>
        <H1>一页 · 全栈 Code Review</H1>
        <Text tone="secondary">
          范围：backend（app/db/llm/score/mocks/tests）+ frontend（App/api/components/styles）+ README。静态审阅，未跑完整安全渗透。
        </Text>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value={String(FINDINGS.length)} label="问题条目" />
        <Stat value={String(high)} label="高" tone="danger" />
        <Stat value={String(mid)} label="中" tone="warning" />
        <Stat value={String(low)} label="低" />
      </Grid>

      <Callout tone="warning" title="总评">
        作为考试向「一句话生成单页」应用，主链路完整、降级与打分门槛清楚。上线或对外演示前，优先处理预览 iframe 同源脚本风险、读路径上的 _refresh_workspace，以及生成并发互斥。文档与双线赛跑死代码应尽快对齐，避免评审误解产品行为。
      </Callout>

      <Stack gap={8}>
        <H2>亮点</H2>
        {STRENGTHS.map((item) => (
          <Text key={item}>• {item}</Text>
        ))}
      </Stack>

      <Divider />

      <Stack gap={12}>
        <H2>问题表</H2>
        <Table
          headers={["ID", "级别", "领域", "问题"]}
          rows={FINDINGS.map((f) => [f.id, f.severity, f.area, f.title])}
        />
      </Stack>

      <Stack gap={12}>
        <H2>分条</H2>
        <Grid columns={1} gap={10}>
          {FINDINGS.map((f) => (
            <Card key={f.id}>
              <CardHeader
                trailing={
                  <Pill
                    tone={f.severity === "高" ? "deleted" : f.severity === "中" ? "warning" : "neutral"}
                    active={f.severity !== "低"}
                  >
                    {f.severity}
                  </Pill>
                }
              >
                <Text weight="semibold">
                  {f.id} · {f.title}
                </Text>
              </CardHeader>
              <CardBody>
                <Stack gap={6}>
                  <Text tone="secondary">{f.area}</Text>
                  <Text>{f.detail}</Text>
                  <Text tone="secondary" style={{ fontFamily: theme.font.mono, fontSize: 12 }}>
                    {f.where}
                  </Text>
                </Stack>
              </CardBody>
            </Card>
          ))}
        </Grid>
      </Stack>

      <Divider />

      <Stack gap={10}>
        <H2>建议落地顺序</H2>
        <H3>P0</H3>
        <Text>修 iframe sandbox（去 allow-same-origin 或隔离源）；给 generate/iterate 条件更新锁。</Text>
        <H3>P1</H3>
        <Text>把 _refresh_workspace 移出热路径（迁移脚本/一次性后台）；对齐 README 与删除死代码。</Text>
        <H3>P2</H3>
        <Text>合并重复项目时迁移 messages；按品类调整 score；公网加限流；补安全/前端回归测试。</Text>
      </Stack>

      <Callout tone="info" title="和上次 UI Review 的关系">
        UI 项（吸底输入、token、组件拆分等）已在前一轮落地。本报告聚焦架构、安全、数据与后端一致性；不再重复纯样式问题。
      </Callout>
    </Stack>
  );
}
