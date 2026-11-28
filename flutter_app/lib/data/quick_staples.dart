class QuickStaple {
  const QuickStaple({
    required this.id,
    required this.name,
    required this.emoji,
    this.unit = "個",
    this.split = false,
  });

  final String id;
  final String name;
  final String emoji;
  final String unit;
  final bool split;
}

/// 1タップ追加。トマト・きゅうりは外し、ひき肉は1ボタンのまま。
const quickStaples = [
  QuickStaple(id: "onion", name: "玉ねぎ", emoji: "🧅"),
  QuickStaple(id: "potato", name: "じゃがいも", emoji: "🥔"),
  QuickStaple(id: "carrot", name: "にんじん", emoji: "🥕", unit: "本"),
  QuickStaple(id: "cabbage", name: "キャベツ", emoji: "🥬"),
  QuickStaple(id: "garlic", name: "にんにく", emoji: "🧄", unit: "片"),
  QuickStaple(id: "negi", name: "ねぎ", emoji: "🌿", unit: "本"),
  QuickStaple(id: "moyashi", name: "もやし", emoji: "🌱", unit: "袋"),
  QuickStaple(id: "mushroom", name: "きのこ", emoji: "🍄", unit: "袋"),
  QuickStaple(id: "egg", name: "卵", emoji: "🥚"),
  QuickStaple(id: "milk", name: "牛乳", emoji: "🥛", unit: "本"),
  QuickStaple(
    id: "minced_meat",
    name: "ひき肉（牛・豚・鶏）",
    emoji: "🍖",
    unit: "g",
  ),
  QuickStaple(id: "pork", name: "豚肉", emoji: "🐷", unit: "g"),
  QuickStaple(id: "chicken", name: "鶏肉", emoji: "🐔", unit: "g"),
  QuickStaple(id: "beef", name: "牛肉", emoji: "🐮", unit: "g"),
  QuickStaple(id: "ginger", name: "しょうが", emoji: "🫚", unit: "かけ"),
  QuickStaple(id: "tofu", name: "豆腐", emoji: "🫘", unit: "丁"),
  QuickStaple(id: "rice", name: "米", emoji: "🍚", unit: "合"),
  QuickStaple(id: "pasta", name: "パスタ", emoji: "🍝", unit: "袋"),
  QuickStaple(id: "bread", name: "食パン", emoji: "🍞", unit: "斤"),
  QuickStaple(id: "salmon", name: "鮭", emoji: "🐟", unit: "切れ"),
];
