import type { KnowledgePoint } from "../api/types";

export function knowledgeDeleteRecords(points: KnowledgePoint[]) {
  return points.flatMap(point => point.grouped_records?.length
    ? point.grouped_records
    : [{ id: point.id, name: point.name }]);
}

export function KnowledgeDeleteSummary({ points }: { points: KnowledgePoint[] }) {
  const records = knowledgeDeleteRecords(points);
  return <div className="space-y-2">
    <p>将删除 {points.length} 个知识点及其掌握证据和关联。原课程、资料和题目会保留。</p>
    {records.length > points.length && <p>其中有合并显示的知识点，本次共删除 {records.length} 条记录。</p>}
    <ul aria-label="待删除记录" className="max-h-40 list-disc overflow-auto break-words pl-5">
      {records.map(record => <li key={record.id}>{record.name}</li>)}
    </ul>
  </div>;
}
