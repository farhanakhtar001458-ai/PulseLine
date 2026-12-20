import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, Text, TextInput, View } from "react-native";
import { api, type Expense, type Plan } from "../api";
import { Badge, Button, Card, SectionTitle } from "../components";
import { money, theme } from "../theme";

export default function PlannerScreen({ onBack }: { onBack: () => void }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [title, setTitle] = useState("");
  const [budget, setBudget] = useState("");
  const [itemTitle, setItemTitle] = useState("");
  const [itemCost, setItemCost] = useState("");
  const [amount, setAmount] = useState("");
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const [planData, expenseData] = await Promise.all([api.plans(), api.expenses()]);
      setPlan(planData.plans[0] ?? null);
      setExpenses(expenseData.expenses);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your plan");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function createPlan() {
    if (!title.trim()) return;
    try {
      await api.createPlan(title.trim(), budget ? Number(budget) : null);
      setTitle("");
      setBudget("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the plan");
    }
  }

  async function addItem() {
    if (!plan || !itemTitle.trim()) return;
    try {
      await api.addPlanItem(plan.id, {
        title: itemTitle.trim(),
        kind: "test",
        estimated_cost: itemCost ? Number(itemCost) : null,
      });
      setItemTitle("");
      setItemCost("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add the item");
    }
  }

  async function addExpense() {
    if (!label.trim() || !amount) return;
    try {
      await api.addExpense({
        label: label.trim(),
        amount: Number(amount),
        category: "diagnostics",
        kind: "actual",
        incurred_on: new Date().toISOString().slice(0, 10),
      });
      setLabel("");
      setAmount("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record the expense");
    }
  }

  return (
    <ScrollView
      contentContainerStyle={{ padding: 20, paddingBottom: 40 }}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />
      }
      keyboardShouldPersistTaps="handled"
    >
      <Text onPress={onBack} style={{ fontSize: 12, color: theme.color.muted }}>← Back</Text>
      <Text style={[theme.type.display, { marginTop: 6 }]}>Care planner</Text>
      <Text style={[theme.type.small, { marginTop: 4, marginBottom: 14 }]}>
        Estimated versus actually paid. Reminders appear in-app; push needs FCM credentials on the server.
      </Text>
      {error && <Text style={{ color: theme.color.alert, fontSize: 12, marginBottom: 8 }}>{error}</Text>}

      {plan ? (
        <>
          <Card>
            <SectionTitle>{plan.title}</SectionTitle>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <View>
                <Text style={theme.type.micro}>ESTIMATED</Text>
                <Text style={{ fontSize: 20, fontWeight: "600" }}>{money(plan.totals.estimated)}</Text>
              </View>
              <View>
                <Text style={theme.type.micro}>ACTUAL</Text>
                <Text style={{ fontSize: 20, fontWeight: "600", color: theme.color.accent }}>
                  {money(plan.totals.actual)}
                </Text>
              </View>
              <View>
                <Text style={theme.type.micro}>REMAINING</Text>
                <Text style={{ fontSize: 20, fontWeight: "600" }}>{money(plan.totals.remaining)}</Text>
              </View>
            </View>
            {plan.items.map((item) => (
              <View key={item.id} style={{ marginTop: 10, borderTopWidth: 1, borderTopColor: theme.color.line, paddingTop: 8 }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                  <Text style={{ fontSize: 12.5, color: item.status === "completed" ? theme.color.muted : theme.color.ink }}>
                    {item.title}
                  </Text>
                  <Text style={{ fontSize: 12.5, fontWeight: "600" }}>
                    {money(item.actual_cost ?? item.estimated_cost)}
                  </Text>
                </View>
                <Text style={{ fontSize: 10.5, color: theme.color.muted, marginTop: 2 }}>{item.status}</Text>
              </View>
            ))}
          </Card>

          <Card style={{ marginTop: 12 }}>
            <SectionTitle>Add a costed item</SectionTitle>
            <TextInput value={itemTitle} onChangeText={setItemTitle} placeholder="MRI knee" style={input} />
            <TextInput value={itemCost} onChangeText={setItemCost} placeholder="Estimated ₹" keyboardType="numeric" style={input} />
            <View style={{ marginTop: 8 }}>
              <Button label="Add to plan" onPress={addItem} disabled={!itemTitle.trim()} />
            </View>
          </Card>
        </>
      ) : (
        <Card>
          <SectionTitle>Start a plan</SectionTitle>
          <TextInput value={title} onChangeText={setTitle} placeholder="e.g. Mother's knee treatment" style={input} />
          <TextInput value={budget} onChangeText={setBudget} placeholder="Budget ₹ (optional)" keyboardType="numeric" style={input} />
          <View style={{ marginTop: 8 }}>
            <Button label="Create plan" onPress={createPlan} disabled={!title.trim()} />
          </View>
        </Card>
      )}

      <Card style={{ marginTop: 12 }}>
        <SectionTitle action={<Badge label={`${expenses.length} logged`} />}>Record what you paid</SectionTitle>
        <TextInput value={label} onChangeText={setLabel} placeholder="What was it for?" style={input} />
        <TextInput value={amount} onChangeText={setAmount} placeholder="Amount ₹" keyboardType="numeric" style={input} />
        <View style={{ marginTop: 8 }}>
          <Button label="Save expense" onPress={addExpense} variant="secondary" disabled={!label.trim() || !amount} />
        </View>
        {expenses.slice(0, 5).map((expense) => (
          <View key={expense.id} style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 8 }}>
            <Text style={{ fontSize: 12, color: theme.color.muted, flex: 1 }} numberOfLines={1}>{expense.label}</Text>
            <Text style={{ fontSize: 12, fontWeight: "600" }}>{money(expense.amount)}</Text>
          </View>
        ))}
      </Card>
    </ScrollView>
  );
}

const input = {
  borderWidth: 1,
  borderColor: theme.color.line,
  borderRadius: theme.radius.sm,
  paddingHorizontal: 12,
  paddingVertical: 9,
  fontSize: 13.5,
  color: theme.color.ink,
  marginTop: 8,
};
