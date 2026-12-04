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
    note: "一句话 → Mike 简报 → Alex 生成单页 HTML → iframe 预览",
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
    status: "部分",
    note: "项目/版本在 SQLite+cookie 已持久；预览 iframe 已去掉 allow-same-origin，预览内 localStorage 刷新工作台后可能不保留（下载 HTML 单独打开仍可验证持久化）",
  },
  {
    item: "基本使用流程（初始化/主流程）",
    status: "已满足",
    note: "匿名工作区 cookie 即初始化；生成→预览→迭代闭环完整；无注册符合题目",
  },
  {
    item: "至少一个延展能力",
    status: "已满足",
    note: "对话迭代、版本切换、分享链接、下载、无 Key mock——已超「至少一个」",
  },
  {
    item: "可测试在线链接（非 localhost）",
    status: "阻断",
    note: "说明.md / README 仍写「部署后填写」；仓库尚未 git init/remote；这是铁律第 1 条",
  },
  {
    item: "GitHub public 源码",
    status: "阻断",
    note: "DeepWisdom-ROOT 当前 no-git；无 public 仓库 = 铁律第 2 条未过",
  },
  {
    item: "说明文档（思路/完成度/扩展）",
    status: "部分",
    note: "说明.md 有结构，但链接空、模块描述仍写「两个版本」、部分文案与现状不符，需改后再贴回收处",
  },
];

const BONUS: Row[] = [
  {
    item: "赛马模式（多路并行+打分择优）",
    status: "未做",
    note: "指南强烈推荐；代码里双线赛跑已删。确定性打分还在，但没有一次出两版对照选用",
  },
  {
    item: "对话式迭代",
    status: "已满足",
    note: "有 Key 可按意见重生成；无 Key 仅主色——演示应用 Key 或先演示改色",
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
    note: "ThinkPanel、版本卡、吸底输入、预览圆角已对齐；非像素级复刻，够用",
  },
  {
    item: "无 Key / 断网可演示",
    status: "已满足",
    note: "mock 示例页 + 冷却/锁；符合额度纪律",
  },
  {
    item: "提交 AI 账单作加分",
    status: "未做",
    note: "题目可选：Cursor 等充值账单截图，未准备",
  },
];

const FIXES: Row[] = [
  {
    item: "部署 Zeabur/Railway + 持久卷 DATA_DIR",
    status: "未做",
    note: "Dockerfile 已就绪（0.0.0.0 / PORT / 多阶段构建）；缺实际上线与无痕验证",
  },
  {
    item: "git init → public 仓库 + .gitignore",
    status: "未做",
    note: ".gitignore 已排除 .env/data/node_modules；勿提交 .env（本地有 Key）",
  },
  {
    item: "更新说明.md 与回收文档粘贴",
    status: "未做",
    note: "填链接；改掉「两个版本」表述；写明单路生成+打分验收；主动写清未做赛马",
  },
  {
    item: "恢复或补强赛马（创新性）",
    status: "未做",
    note: "若时间够：generate 再并行 2 路 + 打分择优/对话选用；创新性维度最稳亮点",
  },
  {
    item: "预览内 localStorage 演示策略",
    status: "部分",
    note: "录屏/答辩时用「下载 HTML 双击打开」证明持久化，避免只在沙箱预览里刷新误判",
  },
  {
    item: "手机流量打开线上链接",
    status: "未做",
    note: "部署检查清单必做",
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
  const partial = [...MUST, ...BONUS].filter((r) => r.status === "部分").length;

  return (
    <Stack gap={20} style={{ padding: 20 }}>
      <Stack gap={8}>
        <H1>笔试对照审计：题目 × 避坑指南 × 一页</H1>
        <Text tone="secondary">
          依据飞书「ROOT 全栈岗位笔试」原文与《Atoms笔试避坑指南_v2》，对照当前 DeepWisdom-ROOT
          实现。重点区分：已满足 / 部分 / 未做 / 提交阻断项。
        </Text>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value={String(ok)} label="硬性已满足" tone="success" />
        <Stat value={String(block)} label="提交阻断" tone="danger" />
        <Stat value={String(partial)} label="部分对齐" tone="warning" />
        <Stat value="赛马" label="最缺亮点" tone="warning" />
      </Grid>

      <Callout tone="danger" title="现在最大的风险不是功能，是交付">
        铁律三条里，本地闭环大体已过；但「在线链接」和「GitHub public」仍是空的——无痕打不开 =
        前面做得再好也归零。请先部署 + 建仓，再谈赛马加分。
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
        <H2>三、仍存在的问题与改进点</H2>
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
        <H2>四、评分维度对照（你现在大概站哪）</H2>
        <H3>完成度</H3>
        <Text>本地高；线上未交付则整体仍算未完成。</Text>
        <H3>工程思维</H3>
        <Text>
          选型（单文件 HTML + SQLite + mock 兜底）与取舍说明总体清楚；说明.md
          需与「已砍赛马、单路生成」对齐，显得更清醒。
        </Text>
        <H3>用户体验</H3>
        <Text>示例 chip、加载态、错误条、Atoms 风 UI 已具备；无 Key 迭代能力偏窄需在文档写明。</Text>
        <H3>创新性</H3>
        <Text>短板：缺赛马。版本/分享/打分验收是加分，但指南点名赛马最贴产品。</Text>
        <H3>可交付性</H3>
        <Text>Dockerfile/README/测试好；缺 public 仓与活链接 → 本维目前最弱。</Text>
      </Stack>

      <Callout tone="info" title="建议提交前 90 分钟顺序">
        1) git init + 确认无 .env → push public；2) Zeabur/Railway 挂 /data 部署，无痕+手机流量跑通；3)
        填说明.md 链接并纠正过时表述；4) 有余力再加回 2 路赛马；5) 可选附 AI
        工具账单截图。
      </Callout>

      <Text tone="secondary" style={{ fontFamily: theme.font.mono, fontSize: 12 }}>
        源：deepwisdom.feishu.cn wiki EHf8… · Atoms笔试避坑指南_v2 · DeepWisdom-ROOT 当前树
      </Text>
    </Stack>
  );
}
