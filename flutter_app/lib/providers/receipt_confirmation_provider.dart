import "package:flutter_riverpod/flutter_riverpod.dart";

import "../data/receipt_mock.dart";
import "../models/receipt_item.dart";

class ReceiptConfirmationNotifier extends Notifier<List<ReceiptDraftItem>> {
  @override
  List<ReceiptDraftItem> build() => sampleReceiptItems();

  void loadItems(List<ReceiptDraftItem> items) {
    state = List<ReceiptDraftItem>.from(items);
  }

  void updateExpirationDate(String itemId, DateTime newDate) {
    final day = DateTime(newDate.year, newDate.month, newDate.day);
    state = [
      for (final item in state)
        if (item.id == itemId) item.copyWith(expirationDate: day) else item,
    ];
  }

  void clearExpirationDate(String itemId) {
    state = [
      for (final item in state)
        if (item.id == itemId) item.copyWith(clearExpiration: true) else item,
    ];
  }

  /// モックの一括登録。API接続前は件数だけ返す。
  int confirmAll() => state.length;
}

final receiptConfirmationProvider =
    NotifierProvider<ReceiptConfirmationNotifier, List<ReceiptDraftItem>>(
  ReceiptConfirmationNotifier.new,
);
