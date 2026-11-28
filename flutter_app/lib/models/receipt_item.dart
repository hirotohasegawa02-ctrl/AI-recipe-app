class ReceiptDraftItem {
  const ReceiptDraftItem({
    required this.id,
    required this.name,
    this.quantity,
    this.unit = "",
    this.category = "",
    this.expirationDate,
    this.isPerishable = true,
    this.price = 0,
    this.origin = "",
  });

  final String id;
  final String name;
  final double? quantity;
  final String unit;
  final String category;
  final DateTime? expirationDate;
  final bool isPerishable;
  final int price;
  final String origin;

  String get quantityLabel {
    if (quantity == null) return "あり";
    final qty = quantity!;
    final qtyText = qty == qty.roundToDouble() ? qty.toInt().toString() : qty.toString();
    return unit.isEmpty ? qtyText : "$qtyText$unit";
  }

  ReceiptDraftItem copyWith({
    String? id,
    String? name,
    double? quantity,
    String? unit,
    String? category,
    DateTime? expirationDate,
    bool clearExpiration = false,
    bool? isPerishable,
    int? price,
    String? origin,
  }) {
    return ReceiptDraftItem(
      id: id ?? this.id,
      name: name ?? this.name,
      quantity: quantity ?? this.quantity,
      unit: unit ?? this.unit,
      category: category ?? this.category,
      expirationDate: clearExpiration ? null : (expirationDate ?? this.expirationDate),
      isPerishable: isPerishable ?? this.isPerishable,
      price: price ?? this.price,
      origin: origin ?? this.origin,
    );
  }
}

bool itemIsPerishable(String name, [String category = ""]) {
  final text = name.trim();
  final cat = category.trim();
  const nonPerishable = [
    "しょうゆ",
    "醤油",
    "みりん",
    "酢",
    "油",
    "砂糖",
    "塩",
    "こしょう",
    "胡椒",
    "料理酒",
    "ごま油",
    "オリーブ",
    "コンソメ",
    "味噌",
    "みそ",
    "玉ねぎ",
    "たまねぎ",
    "じゃがいも",
    "にんじん",
    "人参",
    "にんにく",
    "しょうが",
    "生姜",
    "ごぼう",
    "れんこん",
    "里芋",
    "米",
    "パスタ",
    "小麦粉",
  ];
  const perishable = [
    "肉",
    "豚",
    "牛",
    "鶏",
    "ひき肉",
    "魚",
    "鮭",
    "マグロ",
    "刺身",
    "えび",
    "エビ",
    "牛乳",
    "ミルク",
    "ヨーグルト",
    "豆腐",
    "納豆",
    "卵",
    "食パン",
    "パン",
    "もやし",
    "レタス",
    "ほうれん草",
    "きのこ",
    "ねぎ",
    "キャベツ",
    "トマト",
    "きゅうり",
    "ハム",
    "ベーコン",
    "ソーセージ",
  ];
  if (cat == "調味料") return false;
  if (nonPerishable.any(text.contains)) return false;
  if (cat == "水産物（魚介類）" || cat == "畜産物（肉・卵・乳製品）") return true;
  if (perishable.any(text.contains)) return true;
  if (cat == "農産物（野菜・果物）") return true;
  return false;
}
