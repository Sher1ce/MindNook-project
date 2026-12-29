/**
 * 确定性苏格拉底反向教学引擎（费曼学习法）：
 * - 零延迟、离线/现场演示 100% 稳定
 * - 内置 3 个大学高频考点剧本，自动识别常见概念混淆与遗漏边界
 */

export type ReverseTopicId = "limit_vs_value" | "lhopital_conditions" | "binary_search_bounds";

export interface ReverseTopicScript {
  id: ReverseTopicId;
  subject: string;
  title: string;
  shortTitle: string;
  tagline: string;
  openingQuestion: string;
  keyPoints: {
    id: string;
    label: string;
    pattern: RegExp;
  }[];
  misconceptions: {
    id: string;
    label: string;
    detect: (text: string) => boolean;
    challengeReply: string;
    advice: string;
  }[];
  sampleMisconceptionAnswer: string;
  sampleClearAnswer: string;
}

export interface ReverseChatMessage {
  id: string;
  role: "ai_student" | "user_teacher";
  content: string;
  detectedNote?: string;
}

export interface ReverseEvaluationResult {
  topicId: ReverseTopicId;
  topicTitle: string;
  clarityScore: number;
  rounds: number;
  coveredLabels: string[];
  blindSpots: string[];
  suggestions: string[];
  verdictLabel: string;
}

export const REVERSE_TOPICS: readonly ReverseTopicScript[] = [
  {
    id: "limit_vs_value",
    subject: "高等数学",
    title: "函数极限与函数值存在",
    shortTitle: "极限与函数值",
    tagline: "厘清「去心邻域趋近」与「该点取值、连续性」的边界",
    openingQuestion:
      "老师你好！我在复习高数极限时一直有点糊涂：如果 lim(x→x₀) f(x) = A 存在，是不是说明 f(x) 在 x₀ 这一点一定有定义，而且 f(x₀) 就等于 A 呀？你能给我讲明白吗？",
    keyPoints: [
      {
        id: "punctured_neighborhood",
        label: "极限只看 x₀ 去心邻域内的趋近趋势，与该点是否有定义无关",
        pattern: /(去心|邻域|附近|趋近|靠近|无关|不一定有定义|可以没定义|挖空|空心|不要求.*定义)/i,
      },
      {
        id: "counterexample",
        label: "能举出反例（如 (x²-1)/(x-1) 或 sin(x)/x 在间断点处）",
        pattern: /(sin\s*\(?x\)?\s*\/\s*x|x\^?2\s*-\s*1|x²\s*-\s*1|分段|间断点|挖掉|比如|例如|举个例)/i,
      },
      {
        id: "continuity_bridge",
        label: "指出「极限值等于函数值」其实是函数在该点连续的条件",
        pattern: /(连续|左右极限.*相等|极限.*等于.*函数值.*连续|额外条件)/i,
      },
    ],
    misconceptions: [
      {
        id: "equate_limit_value",
        label: "将「极限存在」误认为「该点必有定义或直接代入等于函数值」",
        detect: (text) =>
          /(一定有定义|肯定有定义|必须有定义|就是函数值|直接代入就能|直接带入就能)/.test(text) &&
          !/(不一定|未必|并非|不能直接|不是)/.test(text),
        challengeReply:
          "咦，等一下老师！我试了 f(x) = (x² - 1)/(x - 1)，它在 x = 1 处分母为 0、根本没有定义，没法直接代入，但化简成 x + 1 后当 x 无限靠近 1 时值越来越接近 2。这种情况极限算存在吗？为什么不用管 f(1) 呢？",
        advice: "用 (x²-1)/(x-1) 在 x=1 处的图像强化「空心点仍有极限」的直觉，区分极限定义与连续定义。",
      },
      {
        id: "confuse_one_sided",
        label: "未强调左右极限必须都存在且相等",
        detect: (text) => /(只要左极限|只要右极限|一边趋近就行)/.test(text),
        challengeReply:
          "那如果一个分段函数在 x = 0 左边趋近 1、右边趋近 2，它只有一边靠近还算极限存在吗？左右两边必须满足什么关系？",
        advice: "复习双侧极限充要条件：左极限与右极限均存在且相等，极限才存在。",
      },
    ],
    sampleMisconceptionAnswer:
      "极限存在说明函数在 x0 处一定有定义，把 x0 直接代入就能算出极限值，所以极限就是函数值。",
    sampleClearAnswer:
      "极限只看 x 趋近 x0 的去心邻域变化，和 f(x0) 有没有定义无关；比如 (x²-1)/(x-1) 在 x=1 无定义但极限是 2，只有函数连续时极限才等于函数值。",
  },
  {
    id: "lhopital_conditions",
    subject: "高等数学",
    title: "洛必达法则适用条件",
    shortTitle: "洛必达适用条件",
    tagline: "避免见分式就求导，掌握三大前提与「不能反推」陷阱",
    openingQuestion:
      "老师救命！我做极限题的时候，只要看到分数就习惯上下同时求导用洛必达法则，但考试老算错。到底要满足哪些前提才能用洛必达，什么时候绝对不能用呀？",
    keyPoints: [
      {
        id: "indeterminate_form",
        label: "先验明必须为 0/0 或 ∞/∞ 型未定式",
        pattern: /(0\s*\/\s*0|∞\s*\/\s*∞|未定式|不定型|零比零|无穷比无穷)/i,
      },
      {
        id: "differentiable_nonzero",
        label: "去心邻域内分子分母可导且分母导数不为 0",
        pattern: /(可导|分母.*导数.*不.*0|g'\(x\)|邻域.*导)/i,
      },
      {
        id: "converse_trap",
        label: "求导后比值极限需存在（或为∞），若不存在不能反推原极限不存在",
        pattern: /(求导后.*存在|不能反推|振荡|死循环|原极限.*仍.*存在|sin\s*x)/i,
      },
    ],
    misconceptions: [
      {
        id: "any_fraction",
        label: "忽略 0/0 或 ∞/∞ 未定式前提，误以为所有分式都可直接上下求导",
        detect: (text) =>
          /(只要.*分式|看到分数就能|直接上下求导|都可以用洛必达)/.test(text) &&
          !/(不能|先看|必须.*0\/0|未定式)/.test(text),
        challengeReply:
          "可是老师，我刚才对 lim(x→1) (x + 1)/(x + 2) 也上下同时求导了，结果变成 1/1 = 1，但直接代入明明是 2/3 呀！为什么这一题用洛必达会算错呢？",
        advice: "每次动笔前先做「未定式检查」：把极限点试代入分子分母，非 0/0 或 ∞/∞ 严禁使用洛必达。",
      },
      {
        id: "reverse_implication",
        label: "误认为「求导后极限不存在 ⇒ 原极限一定不存在」",
        detect: (text) =>
          /(求导后.*不存在.*原极限.*不存在|导数比值不存在.*就没有极限)/.test(text) &&
          !/(不能反推|未必|不一定)/.test(text),
        challengeReply:
          "等等！我看参考书上有道题 lim(x→∞) (x + sin x)/x，直接拆成 1 + (sin x)/x 极限明明是 1；但上下求导会变成 1 + cos x 振荡不存在！这是不是说明求导后不存在时，不能反推原极限不存在？",
        advice: "熟记经典反例 (x + sin x)/x：洛必达是充分条件而非必要条件，求导失败应立刻换等价无穷小或拆项。",
      },
    ],
    sampleMisconceptionAnswer:
      "只要看到分式求极限就可以上下同时求导，如果求导后极限不存在，那原极限也一定不存在。",
    sampleClearAnswer:
      "必须先确认是 0/0 或 ∞/∞ 未定式、去心邻域可导且分母导数不为 0；而且求导后极限若振荡不存在（如 (x+sin x)/x），不能反推原极限不存在。",
  },
  {
    id: "binary_search_bounds",
    subject: "数据结构与算法",
    title: "二分查找边界条件",
    shortTitle: "二分查找边界",
    tagline: "用区间循环不变量一次根治死循环与漏元素",
    openingQuestion:
      "老师，我写二分查找老是死循环或者漏掉最后一个元素！while (left < right) 和 while (left <= right) 到底差在哪，right = mid 还是 mid - 1 我每次都靠蒙，能教我一套推得出来的规则吗？",
    keyPoints: [
      {
        id: "loop_invariant",
        label: "先约定搜索区间的开闭不变量（如 [left, right] 或 [left, right)）",
        pattern: /(闭区间|左闭右开|不变量|区间定义|搜索区间|\[left)/i,
      },
      {
        id: "termination_empty",
        label: "循环条件由「区间是否非空」决定（闭区间用 <=，半开区间用 <）",
        pattern: /(left\s*<=\s*right|left\s*<\s*right|区间为空|空区间|相等.*合法|相等.*空)/i,
      },
      {
        id: "strict_shrink",
        label: "边界更新须保证排除已检元素或区间严格缩小，防死循环与 mid 溢出",
        pattern: /(mid\s*-\s*1|mid\s*\+\s*1|缩小|死循环|溢出|left\s*\+\s*\(right)/i,
      },
    ],
    misconceptions: [
      {
        id: "mix_intervals",
        label: "混淆闭区间与左闭右开区间，或直接写 left = mid 导致二元素死循环",
        detect: (text) =>
          /(差不多|都一样|随便用|直接\s*left\s*=\s*mid)/.test(text) &&
          !/(不变量|区分|死循环|上取整)/.test(text),
        challengeReply:
          "我刚才按 left = mid 写了一版，结果数组只剩两个元素 [3, 5] 且 target = 5 时，mid 向下取整一直等于 left，程序直接卡死循环了！是不是因为没先定死区间是闭区间还是左闭右开，导致区间没缩小呀？",
        advice: "固定使用 [left, right] 双闭区间模板：while (left <= right)，每次排除 mid 后更新为 mid - 1 / mid + 1。",
      },
    ],
    sampleMisconceptionAnswer:
      "while (left < right) 和 <= 差不多，随便写一个，然后把 left = mid 或 right = mid 往中间缩就行。",
    sampleClearAnswer:
      "关键是先固定区间不变量：双闭区间 [left, right] 区间非空条件是 left <= right，检查完 mid 后必须排除它，更新为 left = mid + 1 或 right = mid - 1 保证区间严格缩小。",
  },
];

export interface TurnOutcome {
  aiReply: string;
  detectedNote?: string;
  newlyCovered: string[];
  newlyCaughtBlindSpots: string[];
  shouldFinish: boolean;
}

export function evaluateReverseTurn(
  topic: ReverseTopicScript,
  userText: string,
  roundIndex: number,
  alreadyCoveredIds: Set<string>,
  alreadyBlindSpotIds: Set<string>,
): TurnOutcome {
  const trimmed = userText.trim();
  const newlyCovered: string[] = [];
  const newlyCaughtBlindSpots: string[] = [];

  for (const kp of topic.keyPoints) {
    if (!alreadyCoveredIds.has(kp.id) && kp.pattern.test(trimmed)) {
      newlyCovered.push(kp.id);
    }
  }

  let matchedMisconception: ReverseTopicScript["misconceptions"][number] | null = null;
  for (const mis of topic.misconceptions) {
    if (mis.detect(trimmed)) {
      matchedMisconception = mis;
      if (!alreadyBlindSpotIds.has(mis.id)) {
        newlyCaughtBlindSpots.push(mis.id);
      }
      break;
    }
  }

  const totalCovered = new Set([...alreadyCoveredIds, ...newlyCovered]);
  const missingPoints = topic.keyPoints.filter((kp) => !totalCovered.has(kp.id));

  // 第 3 轮或第 2 轮已全部讲清且无误区 -> 收尾出评估卡
  if (roundIndex >= 3 || (roundIndex >= 2 && missingPoints.length === 0 && !matchedMisconception)) {
    const closing =
      missingPoints.length === 0 && !matchedMisconception
        ? "哇，这一步把最容易混的边界彻底讲透了！我现在不仅知道怎么用，还知道什么时候会踩坑。下面我把这次反向教学的评估整理给你。"
        : matchedMisconception
          ? `谢谢老师耐心讲解！不过刚才那一步我其实还抓到了一个容易混淆的点——「${matchedMisconception.label}」。我把这 3 轮对话里你讲得清楚的地方和还需补牢的盲区整理成评估卡了，我们一起看看。`
          : `谢谢老师！我顺着你的思路懂了一大半，不过关于「${missingPoints[0].label}」还稍微欠一点细节。我已经把这几轮的反向教学评估整理好了，请过目！`;
    return {
      aiReply: closing,
      detectedNote: matchedMisconception
        ? `捕获概念混淆：${matchedMisconception.label}`
        : newlyCovered.length > 0
          ? `已讲清 ${totalCovered.size}/${topic.keyPoints.length} 个核心要点`
          : undefined,
      newlyCovered,
      newlyCaughtBlindSpots,
      shouldFinish: true,
    };
  }

  // 若触发误区，优先温和反例追问
  if (matchedMisconception) {
    return {
      aiReply: matchedMisconception.challengeReply,
      detectedNote: `触发苏格拉底反例追问 · 疑似混淆`,
      newlyCovered,
      newlyCaughtBlindSpots,
      shouldFinish: false,
    };
  }

  // 根据缺失要点生成针对性追问
  if (missingPoints.length > 0) {
    const target = missingPoints[0];
    const followUp = buildTargetedFollowUp(topic.id, target.id, totalCovered.size > 0);
    return {
      aiReply: followUp,
      detectedNote:
        newlyCovered.length > 0
          ? `要点已命中（${totalCovered.size}/${topic.keyPoints.length}），AI 学生继续深挖边界`
          : "AI 学生请求更具体的条件或反例",
      newlyCovered,
      newlyCaughtBlindSpots,
      shouldFinish: false,
    };
  }

  // 第 1 轮就全覆盖，追加一道高阶边界迁移追问
  const transferCheck = buildDeepCheckQuestion(topic.id);
  return {
    aiReply: transferCheck,
    detectedNote: "核心要点已覆盖，进入进阶边界压力追问",
    newlyCovered,
    newlyCaughtBlindSpots,
    shouldFinish: false,
  };
}

function buildTargetedFollowUp(topicId: ReverseTopicId, missingPointId: string, hadProgress: boolean): string {
  const prefix = hadProgress ? "嗯，前面这部分我听明白了！" : "我还是有点抽象……";
  if (topicId === "limit_vs_value") {
    if (missingPointId === "punctured_neighborhood") {
      return `${prefix}具体来说，考察 lim(x→x₀) f(x) 的时候，x 到底能不能真的取到 x₀？如果把图像上 x₀ 那一点挖掉一个空心洞，极限还在吗？`;
    }
    if (missingPointId === "counterexample") {
      return `${prefix}老师能给我举一个具体函数例子吗？最好是「在某点极限存在，但函数值没定义或者不等于极限」的那种。`;
    }
    return `${prefix}那我顺着想一下：既然极限存在不代表函数值相等，那什么时候它们才会正好相等？这对应高数里的哪个概念？`;
  }
  if (topicId === "lhopital_conditions") {
    if (missingPointId === "indeterminate_form") {
      return `${prefix}那第一步最关键的检查是什么？是不是任何分式都能求导，还是必须满足特定的未定式类型（比如哪两种）？`;
    }
    if (missingPointId === "differentiable_nonzero") {
      return `${prefix}确定是 0/0 或 ∞/∞ 之后，分子分母在去心邻域内的可导性和分母导数还有什么必须满足的条件吗？`;
    }
    return `${prefix}还有一个我总踩的坑：如果用完洛必达发现求导后的极限振荡不存在（比如 (x + sin x)/x），是不是就能直接下结论说原极限也不存在？`;
  }
  if (missingPointId === "loop_invariant") {
    return `${prefix}为了以后不靠死记硬背，写二分之前是不是要先定死「搜索区间」是双闭区间 [left, right] 还是左闭右开 [left, right)？它们有什么区别？`;
  }
  if (missingPointId === "termination_empty") {
    return `${prefix}定好区间定义之后，怎么一眼决定 while 里该写 left <= right 还是 left < right 呢？当 left == right 时区间还是非空的吗？`;
  }
  return `${prefix}那每次比较完 nums[mid] 后，为什么有时候写 mid - 1 / mid + 1，什么情况下如果写 left = mid 会导致死循环？`;
}

function buildDeepCheckQuestion(topicId: ReverseTopicId): string {
  if (topicId === "limit_vs_value") {
    return "你讲得好清晰！最后我想自测一道边界题：如果分段函数在 x = 0 处左极限是 1、右极限是 2，且 f(0) = 1，那它在 x = 0 处极限存在吗？连续吗？";
  }
  if (topicId === "lhopital_conditions") {
    return "听懂啦！最后考一下我自己：遇到 lim(x→0) (x - sin x)/x³ 这种需要连用洛必达的题，每次再求导之前是不是都要重新检查是否仍是 0/0 型？";
  }
  return "这套区间不变量方法太好记了！最后再确认一下：如果用左闭右开区间 [left, right)，初始 right 应该设为 n 还是 n - 1，且收缩右边界时该写 right = mid 还是 mid - 1？";
}

export function buildEvaluationResult(
  topic: ReverseTopicScript,
  rounds: number,
  coveredIds: Set<string>,
  caughtBlindSpotIds: Set<string>,
  userMessages: string[],
): ReverseEvaluationResult {
  const totalPoints = topic.keyPoints.length;
  const coveredList = topic.keyPoints.filter((kp) => coveredIds.has(kp.id));
  const missingList = topic.keyPoints.filter((kp) => !coveredIds.has(kp.id));
  const caughtMisconceptions = topic.misconceptions.filter((m) => caughtBlindSpotIds.has(m.id));

  const coverageScore = (coveredList.length / totalPoints) * 72;
  const depthBonus = Math.min(18, userMessages.reduce((sum, msg) => sum + (msg.length >= 24 ? 6 : 3), 0));
  const roundsBonus = rounds >= 2 ? 10 : 5;
  const misconceptionPenalty = caughtMisconceptions.length * 14;
  const clarityScore = Math.max(25, Math.min(98, Math.round(coverageScore + depthBonus + roundsBonus - misconceptionPenalty)));

  const blindSpots: string[] = [
    ...caughtMisconceptions.map((m) => m.label),
    ...missingList.map((kp) => `尚未充分阐述：${kp.label}`),
  ];

  const suggestions: string[] = [
    ...caughtMisconceptions.map((m) => m.advice),
    ...missingList.map((kp) => `下次讲解时主动补全「${kp.label}」，并配 1 个反例验证。`),
  ];

  if (suggestions.length === 0) {
    suggestions.push("已能清晰讲清概念边界与反例，建议 3 天后做 1 道综合变式题巩固长期记忆。");
  }

  const verdictLabel =
    clarityScore >= 85
      ? "接近 Lv.5 能讲明白"
      : clarityScore >= 65
        ? "核心清晰 · 细节可补牢"
        : "发现关键概念盲区 · 建议巩固";

  return {
    topicId: topic.id,
    topicTitle: topic.title,
    clarityScore,
    rounds,
    coveredLabels: coveredList.map((kp) => kp.label),
    blindSpots,
    suggestions,
    verdictLabel,
  };
}
