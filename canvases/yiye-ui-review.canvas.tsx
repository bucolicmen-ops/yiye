import {
  Card,
  CardBody,
  CardHeader,
  Callout,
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

const FINDINGS = [
  {
    id: "P1",
    severity: "高",
    area: "交互 / 布局",
    title: "左侧输入区未固定在底部",
    detail:
      "composer 跟在 transcript 流里一起滚动。长对话时输入框被顶出视口，和 Atoms「底栏固定输入」不一致，也增加二次定位成本。",
    where: ".chat 整列 overflow:auto + .composer 在列表末尾",
  },
  {
    id: "P2",
    severity: "高",
    area: "可信度 / a11y",
    title: "装饰性「+ / 语音」看起来可点",
    detail:
      "composer-tool 永久 disabled，但 opacity:1、颜色与可点控件同级，会让人以为功能可用。tabIndex=-1 也挡不住鼠标尝试。",
    where: "App.tsx composer-bar；styles.css .composer-tool:disabled",
  },
  {
    id: "P3",
    severity: "中",
    area: "设计系统",
    title: "颜色 token 分裂，品牌色不统一",
    detail:
      "--accent 是绿，激活版本是 #7d9aff，发送钮是灰阶，边框有 #e5e5e5 / #e5e7eb / #d1d5db 多套近义色。后续改主题成本高，视觉也偏拼贴。",
    where: ":root vs 大量硬编码 hex",
  },
  {
    id: "P4",
    severity: "中",
    area: "触控 / 可发现性",
    title: "「查看预览」依赖 hover",
    detail:
      "胶囊仅在 :hover / :focus-visible 出现；触控设备几乎看不到 CTA 形态，只能靠整卡可点。建议常驻弱样式或 touch 常显。",
    where: ".version-card-action { opacity:0 }",
  },
  {
    id: "P5",
    severity: "中",
    area: "启动体验",
    title: "恢复工作台时无骨架、无加载反馈",
    detail:
      "bootViewing 只渲染空 chat + empty-preview，无 spinner / skeleton。弱网时像「白屏工作台」。",
    where: "App.tsx !ready && bootViewing 分支",
  },
  {
    id: "P6",
    severity: "中",
    area: "响应式",
    title: "窄屏堆叠后预览可达性差",
    detail:
      "≤960px 改为 column 后 chat 无 max-height，长线程会把 preview 推到很远；preview 仅 min-height:70vh，首屏几乎看不到页面。",
    where: "@media (max-width: 960px)",
  },
  {
    id: "P7",
    severity: "低",
    area: "CSS 结构",
    title: ".preview 规则拆成两段",
    detail:
      "布局属性写在前半，display:flex 又在文件后半重开一段，易漏改、难搜。",
    where: "styles.css ~189 与 ~594",
  },
  {
    id: "P8",
    severity: "低",
    area: "a11y",
    title: "主区域 landmark 语义不足",
    detail:
      "chat / preview 是 section 但无 aria-label；工作台与主页切换时屏幕阅读器缺少区域名称。",
    where: "<section className=\"chat|preview\">",
  },
  {
    id: "P9",
    severity: "低",
    area: "组件化",
    title: "UI 全部堆在 App.tsx",
    detail:
      "~830 行单文件含布局、会话、ThinkPanel、版本卡、菜单。样式同样单文件 ~630 行，评审与回归成本高。",
    where: "frontend/src/App.tsx + styles.css",
  },
  {
    id: "P10",
    severity: "低",
    area: "状态样式冲突",
    title: "全局 button:disabled 与局部覆盖打架",
    detail:
      "全局 opacity:0.6；composer-tool / think-header 再强行 opacity:1。应统一「真禁用」与「装饰禁用」两套 token。",
    where: "button:disabled vs .composer-tool:disabled",
  },
];

const STRENGTHS = [
  "主页 / 工作台双态清晰，URL ?p= 恢复 + ready 门闩避免整页闪回主页",
  "ThinkPanel 折叠、版本卡 hover 预览、圆角预览区，整体已贴近 Atoms 对话工作台",
  "基础 a11y：aria-label / aria-expanded / aria-current / focus-visible / prefers-reduced-motion",
  "GlyphBadge 用 SVG text 居中，规避字标基线偏移",
];

export default function YiyeUiReview() {
  const theme = useHostTheme();
  const high = FINDINGS.filter((f) => f.severity === "高").length;
  const mid = FINDINGS.filter((f) => f.severity === "中").length;
  const low = FINDINGS.filter((f) => f.severity === "低").length;

  return (
    <Stack gap={20} style={{ padding: 20 }}>
      <Stack gap={8}>
        <H1>一页 · UI Code Review</H1>
        <Text tone="secondary">
          范围：frontend/src/App.tsx、styles.css（对话工作台 + 主页）。基于当前源码静态审阅，非视觉走查截图。
        </Text>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value={String(FINDINGS.length)} label="问题条目" />
        <Stat value={String(high)} label="高优先级" tone="danger" />
        <Stat value={String(mid)} label="中优先级" tone="warning" />
        <Stat value={String(low)} label="低优先级" />
      </Grid>

      <Callout tone="info" title="总评">
        信息架构和 Atoms 对齐方向正确，主路径可用。当前短板集中在：输入区未吸底、装饰控件误导、色板未收敛、触控/窄屏与加载态细节。建议先修 P1–P3，再收 token。
      </Callout>

      <Stack gap={10}>
        <H2>做得好的地方</H2>
        <Stack gap={6}>
          {STRENGTHS.map((item) => (
            <Text key={item}>• {item}</Text>
          ))}
        </Stack>
      </Stack>

      <Divider />

      <Stack gap={12}>
        <H2>问题清单</H2>
        <Table
          headers={["ID", "级别", "领域", "问题", "位置"]}
          rows={FINDINGS.map((f) => [
            f.id,
            f.severity,
            f.area,
            f.title,
            f.where,
          ])}
        />
      </Stack>

      <Stack gap={12}>
        <H2>分条说明</H2>
        <Grid columns={1} gap={10}>
          {FINDINGS.map((f) => (
            <Card key={f.id}>
              <CardHeader
                trailing={
                  <Pill
                    tone={
                      f.severity === "高"
                        ? "deleted"
                        : f.severity === "中"
                          ? "warning"
                          : "neutral"
                    }
                    active={f.severity !== "低"}
                  >
                    {f.severity}
                  </Pill>
                }
              >
                <Row gap={8} style={{ alignItems: "center" }}>
                  <Text weight="semibold">
                    {f.id} · {f.title}
                  </Text>
                </Row>
              </CardHeader>
              <CardBody>
                <Stack gap={6}>
                  <Text tone="secondary">{f.area}</Text>
                  <Text>{f.detail}</Text>
                  <Text
                    tone="secondary"
                    style={{ fontFamily: theme.font.mono, fontSize: 12 }}
                  >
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
        <Stack gap={6}>
          <H3>1. 本周</H3>
          <Text>吸底 composer；去掉或真正接入 +/语音；boot 加轻量 loading。</Text>
          <H3>2. 随后</H3>
          <Text>收敛 CSS 变量（bg/line/accent/active/send）；版本卡触控常显 CTA；合并 .preview 规则。</Text>
          <H3>3. 结构</H3>
          <Text>拆 Composer / VersionCard / ThinkPanel / ChatPane；chat/preview 补 aria-label。</Text>
        </Stack>
      </Stack>
    </Stack>
  );
}
