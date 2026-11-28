class HouseholdOption {
  const HouseholdOption({required this.key, required this.label});

  final String key;
  final String label;
}

const householdCustomOptions = [
  HouseholdOption(key: "reduce_salt", label: "減塩"),
  HouseholdOption(key: "high_protein", label: "高タンパク"),
  HouseholdOption(key: "low_carb", label: "糖質オフ（ロカボ）"),
  HouseholdOption(key: "kids_mild", label: "子供向け（マイルド）"),
];
