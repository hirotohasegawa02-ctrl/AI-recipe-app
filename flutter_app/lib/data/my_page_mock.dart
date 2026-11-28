import "package:flutter/material.dart";

class FoodMbtiMock {
  const FoodMbtiMock({
    required this.code,
    required this.nickname,
    required this.charTitle,
    required this.catchcopy,
    required this.emoji,
    required this.letters,
  });

  final String code;
  final String nickname;
  final String charTitle;
  final String catchcopy;
  final String emoji;
  final List<MbtiLetter> letters;
}

class MbtiLetter {
  const MbtiLetter({
    required this.code,
    required this.en,
    required this.ja,
  });

  final String code;
  final String en;
  final String ja;
}

class CookDay {
  const CookDay({required this.date, required this.cooked});

  final DateTime date;
  final bool cooked;
}

class BadgeMock {
  const BadgeMock({
    required this.title,
    required this.caption,
    required this.emoji,
    required this.unlocked,
  });

  final String title;
  final String caption;
  final String emoji;
  final bool unlocked;
}

class RecentCookMock {
  const RecentCookMock({
    required this.id,
    required this.name,
    required this.whenLabel,
    required this.emoji,
    required this.kcal,
    required this.tone,
    this.memo = "",
  });

  final String id;
  final String name;
  final String whenLabel;
  final String emoji;
  final int kcal;
  final Color tone;
  final String memo;
}

class FavoriteMock {
  const FavoriteMock({
    required this.id,
    required this.name,
    required this.subtitle,
    required this.emoji,
  });

  final String id;
  final String name;
  final String subtitle;
  final String emoji;
}

class CookNoteMock {
  const CookNoteMock({
    required this.recipeName,
    required this.dateLabel,
    required this.portion,
    required this.taste,
    required this.difficulty,
    required this.stars,
    required this.comment,
  });

  final String recipeName;
  final String dateLabel;
  final String portion;
  final String taste;
  final String difficulty;
  final int stars;
  final String comment;
}

class FamilyMemberMock {
  const FamilyMemberMock({
    required this.name,
    required this.role,
    required this.you,
  });

  final String name;
  final String role;
  final bool you;
}

class MyPageMock {
  const MyPageMock({
    required this.displayName,
    required this.mbti,
    required this.totalMeals,
    required this.milestoneLabel,
    required this.monthCookedDays,
    required this.monthDayCount,
    required this.streakDays,
    required this.nextBadgeMealsLeft,
    required this.week,
    required this.badges,
    required this.recent,
    required this.favorites,
    required this.notes,
    required this.members,
    required this.inviteCode,
  });

  final String displayName;
  final FoodMbtiMock mbti;
  final int totalMeals;
  final String milestoneLabel;
  final int monthCookedDays;
  final int monthDayCount;
  final int streakDays;
  final int nextBadgeMealsLeft;
  final List<CookDay> week;
  final List<BadgeMock> badges;
  final List<RecentCookMock> recent;
  final List<FavoriteMock> favorites;
  final List<CookNoteMock> notes;
  final List<FamilyMemberMock> members;
  final String inviteCode;

  double get monthProgress {
    if (monthDayCount <= 0) return 0;
    return (monthCookedDays / monthDayCount).clamp(0.0, 1.0);
  }
}

const mockFoodMbti = FoodMbtiMock(
  code: "SFJR",
  nickname: "コク旨爆速満足派",
  charTitle: "満腹プロデューサー",
  catchcopy: "早い・うまい・満腹。胃袋を掴む天才の王道ルート。",
  emoji: "🔥",
  letters: [
    MbtiLetter(code: "S", en: "Sweet", ja: "コク旨"),
    MbtiLetter(code: "F", en: "Fast", ja: "爆速"),
    MbtiLetter(code: "J", en: "Joy", ja: "満足"),
    MbtiLetter(code: "R", en: "Routine", ja: "定番"),
  ],
);

const mockBadges = [
  BadgeMock(title: "はじめての自炊", caption: "1食めを記録", emoji: "🥄", unlocked: true),
  BadgeMock(title: "10食達成", caption: "習慣の入口", emoji: "✨", unlocked: true),
  BadgeMock(title: "100食達成", caption: "もう台所の常連", emoji: "🏆", unlocked: true),
  BadgeMock(title: "週末シェフ", caption: "あと3食", emoji: "👨‍🍳", unlocked: false),
  BadgeMock(title: "連続7日", caption: "連続記録を伸ばす", emoji: "🔥", unlocked: false),
  BadgeMock(title: "おうちの太陽", caption: "家族ごはん", emoji: "☀️", unlocked: false),
];

const mockRecentCooks = [
  RecentCookMock(
    id: "hamburger",
    name: "ハンバーグ",
    whenLabel: "今日・夕食",
    emoji: "🍖",
    kcal: 290,
    tone: Color(0xFFE07A5F),
  ),
  RecentCookMock(
    id: "ginger-pork",
    name: "生姜焼き",
    whenLabel: "昨日・夕食",
    emoji: "🥩",
    kcal: 420,
    tone: Color(0xFFC44536),
  ),
  RecentCookMock(
    id: "nikujaga",
    name: "肉じゃが",
    whenLabel: "2日前",
    emoji: "🥔",
    kcal: 380,
    tone: Color(0xFFD4A017),
  ),
  RecentCookMock(
    id: "miso-soup",
    name: "味噌汁",
    whenLabel: "2日前",
    emoji: "🥣",
    kcal: 80,
    tone: Color(0xFF3B7A4A),
  ),
  RecentCookMock(
    id: "curry-rice",
    name: "カレーライス",
    whenLabel: "土曜",
    emoji: "🍛",
    kcal: 650,
    tone: Color(0xFFB85C38),
  ),
];

const mockFavorites = [
  FavoriteMock(
    id: "hamburger",
    name: "ハンバーグ",
    subtitle: "殿堂入り ・ 洋食",
    emoji: "🍖",
  ),
  FavoriteMock(
    id: "oyakodon",
    name: "親子丼",
    subtitle: "殿堂入り ・ 和食",
    emoji: "🥚",
  ),
  FavoriteMock(
    id: "mapo-tofu",
    name: "麻婆豆腐",
    subtitle: "殿堂入り ・ 中華",
    emoji: "🌶️",
  ),
];

const mockCookNotes = [
  CookNoteMock(
    recipeName: "ハンバーグ",
    dateLabel: "2026/11/16",
    portion: "ちょうどいい",
    taste: "薄め",
    difficulty: "簡単",
    stars: 4,
    comment: "玉ねぎを多めにするとふわっとした。",
  ),
  CookNoteMock(
    recipeName: "生姜焼き",
    dateLabel: "2026/11/15",
    portion: "多め",
    taste: "ちょうどいい",
    difficulty: "普通",
    stars: 5,
    comment: "ご飯が進みすぎた。次は野菜を足す。",
  ),
  CookNoteMock(
    recipeName: "肉じゃが",
    dateLabel: "2026/11/14",
    portion: "ちょうどいい",
    taste: "濃いめ",
    difficulty: "普通",
    stars: 3,
    comment: "味が少し前に出た。みりんを控える。",
  ),
];

const mockFamilyMembers = [
  FamilyMemberMock(name: "あなた", role: "管理者", you: true),
  FamilyMemberMock(name: "パートナー", role: "メンバー", you: false),
  FamilyMemberMock(name: "子ども", role: "メンバー", you: false),
];

const mockNgFoods = [
  "卵",
  "小麦",
  "落花生（ピーナッツ）",
  "かに",
  "カシューナッツ",
  "乳（牛乳・乳製品）",
  "そば",
  "えび",
  "くるみ",
];

const mockSeasonings = [
  "塩",
  "砂糖",
  "しょうゆ",
  "みりん",
  "料理酒",
  "酢",
  "油",
  "サラダ油",
  "オリーブオイル",
  "こしょう",
];

const mockGenders = ["回答しない/その他", "男性", "女性"];
const mockAgeGroups = ["10代", "20代", "30代", "40代", "50代", "60代以上"];
const mockActivities = [
  "低い（デスクワーク中心）",
  "普通（立ち仕事・通勤移動あり）",
  "高い（運動習慣・力仕事）",
];

MyPageMock buildMyPageMock({String displayName = "ゲスト"}) {
  final now = DateTime.now();
  final today = DateTime(now.year, now.month, now.day);
  final cookedAgo = {0, 1, 2, 3, 4};
  final week = List<CookDay>.generate(7, (index) {
    final date = today.subtract(Duration(days: 6 - index));
    final ago = today.difference(date).inDays;
    return CookDay(date: date, cooked: cookedAgo.contains(ago));
  });
  var streak = 0;
  for (final day in week.reversed) {
    if (!day.cooked) break;
    streak += 1;
  }
  final monthDays = DateTime(now.year, now.month + 1, 0).day;
  return MyPageMock(
    displayName: displayName,
    mbti: mockFoodMbti,
    totalMeals: 100,
    milestoneLabel: "100食達成！",
    monthCookedDays: 18,
    monthDayCount: monthDays,
    streakDays: streak,
    nextBadgeMealsLeft: 3,
    week: week,
    badges: mockBadges,
    recent: mockRecentCooks,
    favorites: mockFavorites,
    notes: mockCookNotes,
    members: mockFamilyMembers,
    inviteCode: "SK-4821",
  );
}
