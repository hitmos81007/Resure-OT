import { useMemo } from "react";
import {
  Background,
  Controls,
  Edge,
  Node,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { BusResult, LineResult } from "./api";

export function NetworkTopology({
  buses,
  lines,
}: {
  buses: BusResult[];
  lines: LineResult[];
}) {
  const { nodes, edges } = useMemo(() => {
    const flowNodes: Node[] = buses.map((bus, idx) => {
      const col = idx % 5;
      const row = Math.floor(idx / 5);
      const lowV = bus.vm_pu < 0.94;
      const highV = bus.vm_pu > 1.06;
      const borderColor = lowV || highV ? "#D97706" : "#2563EB";
      return {
        id: String(bus.bus_id),
        position: { x: col * 175 + 20, y: row * 95 + 20 },
        data: {
          label: `Bus ${bus.bus_id} (${bus.vm_pu} pu)`,
        },
        style: {
          background: "#FFFFFF",
          color: "#0F172A",
          border: `1.5px solid ${borderColor}`,
          borderRadius: "8px",
          fontSize: "11px",
          fontWeight: 600,
          fontFamily: "monospace",
          padding: "6px 8px",
          width: 150,
          boxShadow: "0 1px 2px rgba(15,23,42,0.06)",
        },
      };
    });

    const flowEdges: Edge[] = lines.map((line) => ({
      id: `line-${line.line_id}`,
      source: String(line.from_bus),
      target: String(line.to_bus),
      label: `${line.loading_percent}%`,
      style: {
        stroke: line.loading_percent > 85 ? "#DC2626" : "#94A3B8",
        strokeWidth: 2,
      },
      labelStyle: {
        fill: "#475569",
        fontSize: 10,
        fontWeight: 600,
      },
      labelBgStyle: {
        fill: "#FFFFFF",
      },
    }));

    return { nodes: flowNodes, edges: flowEdges };
  }, [buses, lines]);

  return (
    <div className="h-72 w-full rounded-xl border border-[#E2E8F0] bg-[#F8FAFC]">
      <ReactFlow nodes={nodes} edges={edges} fitView proOptions={{ hideAttribution: true }}>
        <Background color="#CBD5E1" gap={16} />
        <Controls />
      </ReactFlow>
    </div>
  );
}
