import "../models/receipt_item.dart";

DateTime _daysFromNow(int days) {
  final now = DateTime.now();
  return DateTime(now.year, now.month, now.day).add(Duration(days: days));
}

/// レシート解析のAI予測を模した確認画面用サンプル。
List<ReceiptDraftItem> sampleReceiptItems() {
  const raw = [
    (
      id: "chicken-thigh",
      name: "鶏もも肉",
      quantity: 300.0,
      unit: "g",
      category: "畜産物（肉・卵・乳製品）",
      days: 2,
      price: 298,
      origin: "国産",
    ),
    (
      id: "pork-belly",
      name: "豚バラ",
      quantity: 200.0,
      unit: "g",
      category: "畜産物（肉・卵・乳製品）",
      days: 3,
      price: 214,
      origin: "国産",
    ),
    (
      id: "milk",
      name: "牛乳",
      quantity: 1.0,
      unit: "本",
      category: "畜産物（肉・卵・乳製品）",
      days: 5,
      price: 198,
      origin: "国産",
    ),
    (
      id: "tofu",
      name: "豆腐",
      quantity: 1.0,
      unit: "丁",
      category: "加工食品・その他",
      days: 3,
      price: 88,
      origin: "国産",
    ),
    (
      id: "onion",
      name: "玉ねぎ",
      quantity: 3.0,
      unit: "個",
      category: "農産物（野菜・果物）",
      days: 30,
      price: 98,
      origin: "国産",
    ),
    (
      id: "carrot",
      name: "にんじん",
      quantity: 2.0,
      unit: "本",
      category: "農産物（野菜・果物）",
      days: 30,
      price: 88,
      origin: "国産",
    ),
    (
      id: "soy-sauce",
      name: "しょうゆ",
      quantity: 1.0,
      unit: "本",
      category: "調味料",
      days: 180,
      price: 198,
      origin: "",
    ),
  ];

  return [
    for (final row in raw)
      ReceiptDraftItem(
        id: row.id,
        name: row.name,
        quantity: row.quantity,
        unit: row.unit,
        category: row.category,
        expirationDate: itemIsPerishable(row.name, row.category) ? _daysFromNow(row.days) : null,
        isPerishable: itemIsPerishable(row.name, row.category),
        price: row.price,
        origin: row.origin,
      ),
  ];
}
