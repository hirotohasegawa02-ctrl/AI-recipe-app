import "dart:async";

import "package:flutter/material.dart";
import "package:shared_preferences/shared_preferences.dart";

import "../api/api_client.dart";

const _lastServingsKey = "last_servings";

class RecipeScreen extends StatefulWidget {
  const RecipeScreen({super.key, required this.api});

  final ApiClient api;

  @override
  State<RecipeScreen> createState() => _RecipeScreenState();
}

class _RecipeScreenState extends State<RecipeScreen> {
  List<dynamic> _recipes = [];
  Map<String, dynamic>? _detail;
  String? _error;
  bool _busy = false;
  final _memo = TextEditingController();
  final _search = TextEditingController();
  Timer? _debounce;
  String _query = "";
  int _servings = 2;
  int _baseServings = 2;
  String _cookingSkill = "普通";

  @override
  void initState() {
    super.initState();
    _load();
    _loadSkill();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _memo.dispose();
    _search.dispose();
    super.dispose();
  }

  Future<void> _loadSkill() async {
    try {
      final me = await widget.api.me();
      if (!mounted) return;
      setState(() => _cookingSkill = "${me["cooking_skill"] ?? "普通"}");
    } catch (_) {}
  }

  Future<void> _load() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final recipes = await widget.api.recipes(q: _query);
      setState(() => _recipes = recipes);
    } catch (err) {
      setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _onSearchChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 280), () {
      _query = value.trim();
      _load();
    });
  }

  Future<void> _restoreServings(int base) async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getInt(_lastServingsKey);
    if (!mounted) return;
    setState(() {
      _baseServings = base < 1 ? 2 : base;
      _servings = (saved ?? _baseServings).clamp(1, 8);
    });
  }

  Future<void> _setServings(int value) async {
    final next = value.clamp(1, 8);
    setState(() => _servings = next);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt(_lastServingsKey, next);
  }

  double get _scale => _servings / (_baseServings < 1 ? 1 : _baseServings);

  Future<void> _open(String id) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final detail = await widget.api.recipeDetail(id);
      try {
        final recs = await widget.api.recipeRecommendations(id);
        detail["recommendations"] = recs["items"] ?? detail["recommendations"];
        detail["missing_nutrients"] = recs["missing_nutrients"] ?? detail["missing_nutrients"];
        detail["boost_foods"] = recs["boost_foods"] ?? detail["boost_foods"];
      } catch (_) {}
      await _restoreServings((detail["servings"] as num?)?.toInt() ?? 2);
      if (!mounted) return;
      setState(() => _detail = detail);
    } catch (err) {
      setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Map<String, dynamic>? get _latestLog {
    final raw = _detail?["latest_log"];
    if (raw is Map<String, dynamic>) return raw;
    if (raw is Map) return Map<String, dynamic>.from(raw);
    return null;
  }

  Future<void> _eatRecipe() async {
    final detail = _detail;
    if (detail == null) return;
    final previous = _latestLog;
    _memo.text = "${previous?["memo"] ?? previous?["comment"] ?? ""}";
    var rating = (previous?["rating"] as num?)?.toInt() ?? 0;
    if (rating < 1 || rating > 5) rating = 4;
    var portion = "${previous?["portion"] ?? "ちょうどよい"}";
    if (portion.isEmpty) portion = "ちょうどよい";
    var taste = "${previous?["taste_intensity"] ?? "普通"}";
    if (taste.isEmpty) taste = "普通";

    final saved = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      builder: (context) {
        return Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
          child: _RatingSheet(
            initialRating: rating,
            initialPortion: portion,
            initialTaste: taste,
            memo: _memo,
            hasPrevious: previous != null,
          ),
        );
      },
    );
    if (saved == null) return;
    try {
      await widget.api.eatMeal({
        "recipe_id": "${detail["id"] ?? ""}",
        "recipe": detail,
        "servings": _servings,
        "slot": "夜",
        "memo": saved["memo"],
        "comment": saved["memo"],
        "rating": saved["rating"],
        "portion": saved["portion"],
        "taste_intensity": saved["taste"],
      });
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("調理ログに保存しました")),
      );
      await _open("${detail["id"]}");
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text("$err")));
    }
  }

  Future<void> _savePrepared() async {
    final detail = _detail;
    if (detail == null) return;
    try {
      await widget.api.savePreparedMeal(
        recipeName: "${detail["name"] ?? "作り置き"}",
        masterRecipeId: "${detail["id"] ?? ""}",
        servings: _servings.toDouble(),
      );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("料理在庫に作り置きしました")),
      );
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text("$err")));
    }
  }

  void _showBoostFood(Map<String, dynamic> food) {
    showModalBottomSheet<void>(
      context: context,
      builder: (context) {
        return Padding(
          padding: const EdgeInsets.fromLTRB(20, 20, 20, 28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                "${food["name"] ?? "おすすめ食材"}",
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 18),
              ),
              const SizedBox(height: 8),
              Text(
                "${food["prep_text"] ?? "そのまま足すだけでOKです。"}",
                style: const TextStyle(height: 1.45),
              ),
              const SizedBox(height: 12),
              Text(
                "補える栄養: ${((food["fills_nutrients"] as List?) ?? []).join("・")}",
                style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant),
              ),
            ],
          ),
        );
      },
    );
  }

  void _showCuttingTerm(Map<String, dynamic> term) {
    final url = "${term["guide_image_url"] ?? ""}".trim();
    showModalBottomSheet<void>(
      context: context,
      builder: (context) {
        return Padding(
          padding: const EdgeInsets.fromLTRB(20, 20, 20, 28),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                "${term["term"] ?? "切り方"}",
                style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 18),
              ),
              const SizedBox(height: 12),
              ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: AspectRatio(
                  aspectRatio: 16 / 9,
                  child: url.isEmpty
                      ? _guidePlaceholder(context)
                      : Image.network(
                          url,
                          fit: BoxFit.cover,
                          errorBuilder: (_, __, ___) => _guidePlaceholder(context),
                        ),
                ),
              ),
              const SizedBox(height: 12),
              Text("${term["explanation"] ?? ""}", style: const TextStyle(height: 1.45)),
            ],
          ),
        );
      },
    );
  }

  Widget _guidePlaceholder(BuildContext context) {
    return ColoredBox(
      color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: const Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.restaurant, size: 36),
            SizedBox(height: 6),
            Text("ガイド画像の準備中"),
          ],
        ),
      ),
    );
  }

  String _amountOf(Map item) {
    final qty = item["quantity"];
    final unit = "${item["unit"] ?? ""}";
    if (qty is num) {
      final scaled = qty * _scale;
      final shown = scaled == scaled.roundToDouble() ? scaled.round().toString() : scaled.toStringAsFixed(1);
      return "$shown$unit";
    }
    final display = "${item["display_amount"] ?? ""}";
    return display.isEmpty ? unit : display;
  }

  List<Map<String, dynamic>> _asMaps(dynamic raw) {
    if (raw is! List) return [];
    return [
      for (final item in raw)
        if (item is Map) Map<String, dynamic>.from(item),
    ];
  }

  @override
  Widget build(BuildContext context) {
    if (_detail != null) {
      final recs = _detail!["recommendations"];
      final missing = ((_detail!["missing_nutrients"] as List?) ?? []).join("、");
      final boosts = _asMaps(_detail!["boost_foods"]);
      final steps = _asMaps(_detail!["steps"]);
      final ingredients = [
        ..._asMaps(_detail!["ingredients"]),
        ..._asMaps(_detail!["seasonings"]),
      ];
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          TextButton(onPressed: () => setState(() => _detail = null), child: const Text("← 一覧へ")),
          Text("${_detail!["name"]}", style: Theme.of(context).textTheme.headlineSmall),
          Text("${_detail!["genre"] ?? ""} / ${_detail!["role"] ?? ""}"),
          if (missing.isNotEmpty) Text("不足しやすい栄養: $missing"),
          const SizedBox(height: 12),
          Text("何人分作るか", style: Theme.of(context).textTheme.titleSmall),
          Row(
            children: [
              Expanded(
                child: Slider(
                  value: _servings.toDouble(),
                  min: 1,
                  max: 8,
                  divisions: 7,
                  label: "$_servings人分",
                  onChanged: (value) => _setServings(value.round()),
                ),
              ),
              Text("$_servings人分"),
            ],
          ),
          Text("材料（基本$_baseServings人分）", style: Theme.of(context).textTheme.titleSmall),
          for (final item in ingredients)
            ListTile(
              dense: true,
              title: Text("${item["name"] ?? ""}"),
              trailing: Text(_amountOf(item)),
            ),
          const SizedBox(height: 8),
          Text("手順", style: Theme.of(context).textTheme.titleSmall),
          for (final step in steps)
            _StepTile(
              step: step,
              showCutting: _cookingSkill == "苦手",
              onTerm: _showCuttingTerm,
            ),
          if (boosts.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text("さくっと足せるおすすめ食材", style: Theme.of(context).textTheme.titleSmall),
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final food in boosts)
                  ActionChip(
                    avatar: const Icon(Icons.eco_outlined, size: 18),
                    label: Text("${food["name"] ?? ""}"),
                    onPressed: () => _showBoostFood(food),
                  ),
              ],
            ),
          ],
          if (recs is List && recs.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text("不足栄養を補うおすすめ", style: Theme.of(context).textTheme.titleSmall),
            SizedBox(
              height: 118,
              child: ListView(
                scrollDirection: Axis.horizontal,
                children: [
                  for (final item in recs)
                    if (item is Map)
                      SizedBox(
                        width: 220,
                        child: Card(
                          child: ListTile(
                            title: Text("${item["recipe"]?["name"] ?? item["name"] ?? ""}"),
                            subtitle: Text("${item["reason"] ?? ""}"),
                            onTap: () => _open("${item["recipe"]?["id"] ?? item["id"] ?? ""}"),
                          ),
                        ),
                      ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 12),
          FilledButton(onPressed: _eatRecipe, child: const Text("作った！")),
          const SizedBox(height: 8),
          OutlinedButton(onPressed: _savePrepared, child: const Text("作り置きする")),
        ],
      );
    }

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
          child: TextField(
            controller: _search,
            decoration: InputDecoration(
              hintText: "レシピ名・食材・読み仮名で検索",
              prefixIcon: const Icon(Icons.search),
              suffixIcon: _query.isEmpty
                  ? null
                  : IconButton(
                      icon: const Icon(Icons.clear),
                      onPressed: () {
                        _search.clear();
                        _query = "";
                        _load();
                      },
                    ),
              border: const OutlineInputBorder(),
              isDense: true,
            ),
            onChanged: _onSearchChanged,
            textInputAction: TextInputAction.search,
            onSubmitted: (value) {
              _debounce?.cancel();
              _query = value.trim();
              _load();
            },
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Text(_error!, style: const TextStyle(color: Colors.red)),
          ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _load,
            child: ListView.builder(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              itemCount: _recipes.isEmpty ? 1 : _recipes.length,
              itemBuilder: (context, index) {
                if (_recipes.isEmpty) {
                  return Padding(
                    padding: const EdgeInsets.only(top: 48),
                    child: Center(child: Text(_busy ? "読み込み中..." : "レシピが見つかりません")),
                  );
                }
                final recipe = _recipes[index] as Map;
                return Card(
                  child: ListTile(
                    title: Text("${recipe["name"]}"),
                    subtitle: Text("${recipe["genre"] ?? ""} / ${recipe["role"] ?? ""}"),
                    onTap: () => _open("${recipe["id"]}"),
                  ),
                );
              },
            ),
          ),
        ),
      ],
    );
  }
}

class _StepTile extends StatelessWidget {
  const _StepTile({
    required this.step,
    required this.showCutting,
    required this.onTerm,
  });

  final Map<String, dynamic> step;
  final bool showCutting;
  final ValueChanged<Map<String, dynamic>> onTerm;

  @override
  Widget build(BuildContext context) {
    final instruction = "${step["instruction"] ?? step["text"] ?? ""}";
    final terms = <Map<String, dynamic>>[
      for (final item in (step["term_explanations"] as List?) ?? [])
        if (item is Map) Map<String, dynamic>.from(item),
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text("${step["step_no"] ?? ""}. $instruction"),
          if (showCutting && terms.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              children: [
                for (final term in terms)
                  ActionChip(
                    visualDensity: VisualDensity.compact,
                    label: Text("${term["term"] ?? "切り方"}"),
                    onPressed: () => onTerm(term),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _RatingSheet extends StatefulWidget {
  const _RatingSheet({
    required this.initialRating,
    required this.initialPortion,
    required this.initialTaste,
    required this.memo,
    required this.hasPrevious,
  });

  final int initialRating;
  final String initialPortion;
  final String initialTaste;
  final TextEditingController memo;
  final bool hasPrevious;

  @override
  State<_RatingSheet> createState() => _RatingSheetState();
}

class _RatingSheetState extends State<_RatingSheet> {
  late int _rating;
  late String _portion;
  late String _taste;

  @override
  void initState() {
    super.initState();
    _rating = widget.initialRating;
    _portion = widget.initialPortion;
    _taste = widget.initialTaste;
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text("今回の評価", style: Theme.of(context).textTheme.titleMedium),
          if (widget.hasPrevious)
            const Padding(
              padding: EdgeInsets.only(top: 4, bottom: 8),
              child: Text("前回の星とメモを入れてあります。そのままでよければ完了をタップ。"),
            ),
          Row(
            children: [
              for (var i = 1; i <= 5; i++)
                IconButton(
                  onPressed: () => setState(() => _rating = i),
                  icon: Icon(i <= _rating ? Icons.star : Icons.star_border),
                  color: Colors.amber,
                ),
            ],
          ),
          const Text("味"),
          Wrap(
            spacing: 8,
            children: [
              for (final label in ["薄め", "普通", "濃いめ"])
                ChoiceChip(
                  label: Text(label),
                  selected: _taste == label,
                  onSelected: (_) => setState(() => _taste = label),
                ),
            ],
          ),
          const SizedBox(height: 8),
          const Text("量"),
          Wrap(
            spacing: 8,
            children: [
              for (final label in ["少なめ", "ちょうどよい", "多め"])
                ChoiceChip(
                  label: Text(label),
                  selected: _portion == label,
                  onSelected: (_) => setState(() => _portion = label),
                ),
            ],
          ),
          TextField(
            controller: widget.memo,
            decoration: const InputDecoration(labelText: "メモ"),
            maxLines: 2,
          ),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: () => Navigator.pop(context, {
              "rating": _rating,
              "portion": _portion,
              "taste": _taste,
              "memo": widget.memo.text.trim(),
            }),
            child: const Text("完了"),
          ),
        ],
      ),
    );
  }
}
