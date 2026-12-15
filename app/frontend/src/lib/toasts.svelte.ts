export interface Toast {
	id: number;
	text: string;
	tone: 'good' | 'bad';
}

class Toasts {
	items = $state<Toast[]>([]);
	private next = 1;

	show(text: string, tone: Toast['tone'] = 'good') {
		const id = this.next++;
		this.items.push({ id, text, tone });
		setTimeout(() => this.dismiss(id), tone === 'bad' ? 7000 : 4000);
	}

	dismiss(id: number) {
		this.items = this.items.filter((t) => t.id !== id);
	}
}

export const toasts = new Toasts();
